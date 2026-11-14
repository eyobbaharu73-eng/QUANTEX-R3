#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════════════════════╗
║         QUANTEX ULTIMATE — Elite Quant Trading OS v1.0             ║
║         Single-File Edition  •  All 11 Modules + 8 Phases          ║
╠══════════════════════════════════════════════════════════════════════╣
║  Phase 1 · Full merge       Phase 5 · Backtester / walk-forward     ║
║  Phase 2 · Execution engine Phase 6 · Adaptive learning upgrade     ║
║  Phase 3 · Multi-timeframe  Phase 7 · Institutional risk engine     ║
║  Phase 4 · Market intel     Phase 8 · Production quality            ║
╠══════════════════════════════════════════════════════════════════════╣
║  python quantex_ultimate.py              → Live (dry-run default)   ║
║  python quantex_ultimate.py --check      → Health check             ║
║  python quantex_ultimate.py --status     → System status            ║
║  python quantex_ultimate.py --demo       → Single demo cycle        ║
║  python quantex_ultimate.py --backtest   → Run full backtester      ║
║  python quantex_ultimate.py --retrain    → Force model retrain      ║
║  python quantex_ultimate.py --reset      → Reset lockdowns          ║
║  python quantex_ultimate.py --testnet    → Binance testnet          ║
║  python quantex_ultimate.py --live       → Enable real execution    ║
╚══════════════════════════════════════════════════════════════════════╝
"""

# ═══════════════════════════════════════════════════════════════════════
# §1  IMPORTS
# ═══════════════════════════════════════════════════════════════════════
from __future__ import annotations
import argparse, hashlib, json, logging, logging.handlers, math
import os, re, signal, sqlite3, sys, tempfile, time, threading, uuid, warnings
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
try:
    from zoneinfo import ZoneInfo
except ImportError:
    ZoneInfo = None

warnings.filterwarnings("ignore")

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
    from ta.momentum import RSIIndicator
    from ta.trend import EMAIndicator, MACD, ADXIndicator
    from ta.volatility import AverageTrueRange, BollingerBands
    TA_OK = True
except ImportError:
    TA_OK = False

try:
    from xgboost import XGBClassifier
    XGB_OK = True
except ImportError:
    XGB_OK = False

try:
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.model_selection import TimeSeriesSplit
    from sklearn.preprocessing import RobustScaler
    from sklearn.metrics import accuracy_score, precision_score
    SKLEARN_OK = True
except ImportError:
    SKLEARN_OK = False

try:
    import joblib
    JOBLIB_OK = True
except ImportError:
    JOBLIB_OK = False

try:
    import requests
    REQUESTS_OK = True
except ImportError:
    REQUESTS_OK = False


# ═══════════════════════════════════════════════════════════════════════
# §2  MASTER CONFIGURATION
# ═══════════════════════════════════════════════════════════════════════
CONFIG: Dict[str, Any] = {
    "asset":             "BTC/USDT",
    "timeframe":         "1h",
    "candle_limit":      600,
    "min_candles":       250,
    "timeframes_mtf":    ["4h", "1h", "15m"],
    "mtf_weights":       {"4h": 0.50, "1h": 0.35, "15m": 0.15},
    "min_confidence":    65.0,
    "strong_confidence": 80.0,
    "min_grade":         "A",
    "initial_equity":    10_000.0,
    "risk_pct":          0.010,
    "max_position_pct":  0.050,
    "atr_sl_multiple":   2.0,
    "rr_minimum":        1.5,
    "daily_limit_pct":   3.0,
    "weekly_limit_pct":  7.0,
    "circuit_breaker":   15.0,
    "min_rr":            1.5,
    "max_stop_atr":      3.0,
    "max_atr_ratio":     3.5,
    "max_total_risk":    5.0,
    "max_per_asset":     3.0,
    "model_dir":         "models",
    "retrain_interval":  24,
    "train_splits":      5,
    "smc_weight":        0.40,
    "ai_weight":         0.35,
    "momentum_weight":   0.25,
    # Market-data transport and execution are deliberately independent.
    # Public candles do not require exchange credentials; paper execution
    # never calls an exchange order endpoint.
    "market_data_mode":  "public",
    "execution_backend": "paper",
    "testnet":           False,  # legacy compatibility; public mode wins
    "dry_run":           True,
    "exchange":          os.environ.get("QUANTEX_MARKET_DATA_EXCHANGE", "kraken"),
    "api_key":           os.environ.get("QUANTEX_API_KEY",    ""),
    "api_secret":        os.environ.get("QUANTEX_API_SECRET", ""),
    "order_type":        "market",
    "max_order_retries": 3,
    "order_timeout_sec": 10,
    "use_futures":       False,
    "telegram_token":    os.environ.get("QUANTEX_TG_TOKEN", ""),
    "telegram_chat":     os.environ.get("QUANTEX_TG_CHAT",  ""),
    "bt_commission":     0.001,
    "bt_slippage":       0.0005,
    "bt_equity":         10_000.0,
    "sleep_buffer_sec":  10,
    "max_retries":       3,
    "retry_delay_sec":   30,
    "watchdog_timeout":  360,
    "max_restarts":      5,
    # ── Phase A (GROQ blueprint v2.0 params) ─────────────────────
    "feature_importance_threshold": 0.005,
    "kelly_fraction":     0.25,
    "max_kelly":          0.05,
    "max_consecutive_losses": 3,
    "cooldown_candles":   5,
    "hmm_n_states":       3,
    "meta_min_trades":    30,
    "calibrator_min_samples": 30,

    # ── Phase B ──────────────────────────────────────────────────────
    "ensemble_lgbm":           True,
    "ensemble_logistic":       True,
    "min_model_agreement":     0.60,
    "wfv_windows":             4,
    "wfv_train_frac":          0.70,
    "wfv_reject_threshold":    0.15,
    "trade_quality_threshold": 70,
    "dynamic_risk_enabled":    True,
    "risk_scale_high_conf":    1.00,
    "risk_scale_mid_conf":     0.60,
    "risk_scale_low_conf":     0.30,
    "risk_scale_drawdown":     0.25,
    "guardian_daily_limit":    3.0,
    "guardian_weekly_limit":   7.0,
    "guardian_consec_losses":  5,
    "guardian_volatility_mult":3.5,
    "online_retrain_every":    50,
    "online_min_window":       30,

    # ── Phase C ──────────────────────────────────────────────────────
    "max_group_exposure_pct":  3.0,
    "min_regime_samples":      80,
    "exec_full_size_threshold":85,
    "exec_reduced_threshold":  60,
    "mc_min_trades":           30,
    "mc_n_paths":              10000,

    # ── Phase E ──────────────────────────────────────────────────────
    "execution_mode":          "normal",   # simulator profile: optimistic | normal | stress
    # STAGE V (Finding #7): when True, _execute() actually waits out
    # ExecutionSimulator's configured latency and re-fetches the real
    # price before computing slippage, so entry-delay price movement is
    # a genuine observation instead of always-null. Off by default --
    # adds real wall-clock delay (0.1-5s) to every trade; under Stage
    # F1 this delay is held under the executing symbol's chdir/root
    # lock. Enable deliberately, understanding that trade-off.
    "simulate_entry_delay":    False,
    "health_pause_threshold":  60.0,
    "readiness_min_trades":    300,
    "readiness_min_win_rate":  55.0,
    "readiness_min_profit_factor": 1.3,
    "readiness_max_drawdown":  15.0,
}

# ═══════════════════════════════════════════════════════════════════════
# §3  LOGGING
# ═══════════════════════════════════════════════════════════════════════
_SECRET_PATTERNS = [
    (re.compile(r"bot\d+:[A-Za-z0-9_-]{8,}"), "bot[REDACTED]"),
    (re.compile(r"\b\d{6,}:[A-Za-z0-9_-]{20,}\b"), "[REDACTED_TOKEN]"),
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]{6,}", re.I), r"\1[REDACTED]"),
    (re.compile(r"((?:api[_-]?key|api[_-]?secret|secret[_-]?key|token)\s*[:=]\s*['\"]?)[A-Za-z0-9._\-]{6,}", re.I), r"\1[REDACTED]"),
]


def redact_secrets(text: Any) -> str:
    """Redact bot tokens, bearer tokens, and secret values from log/error strings (QX-19)."""
    s = str(text)
    for pat, repl in _SECRET_PATTERNS:
        s = pat.sub(repl, s)
    for env_key in ("QUANTEX_TG_TOKEN", "QUANTEX_API_TOKEN", "QUANTEX_SECRET_KEY"):
        val = os.environ.get(env_key, "")
        if val and len(val) >= 6:
            s = s.replace(val, "[REDACTED]")
    return s


class SecretRedactionFilter(logging.Filter):
    """Logging filter that scrubs secrets from log messages and args (QX-19)."""
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            redacted = redact_secrets(rendered)
            if redacted != rendered:
                record.msg = redacted
                record.args = ()
            if record.exc_info:
                record.exc_text = None
        except Exception:
            pass
        return True


def _build_logger(name: str = "quantex") -> logging.Logger:
    os.makedirs("logs", exist_ok=True)
    root = logging.getLogger()
    redactor = SecretRedactionFilter()
    if root.handlers:
        logger = logging.getLogger(name)
        logger.addFilter(redactor)
        return logger
    root.setLevel(logging.DEBUG)
    fmt = logging.Formatter("%(asctime)s | %(levelname)-8s | %(message)s", datefmt="%H:%M:%S")
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)
    ch.addFilter(redactor)
    root.addHandler(ch)
    for fname, lv in [("system.log", logging.DEBUG), ("errors.log", logging.WARNING)]:
        fh = logging.handlers.RotatingFileHandler(
            f"logs/{fname}", maxBytes=5_000_000, backupCount=3)
        fh.setLevel(lv); fh.setFormatter(fmt); fh.addFilter(redactor); root.addHandler(fh)
    logger = logging.getLogger(name)
    logger.addFilter(redactor)
    return logger

log = _build_logger()


# ═══════════════════════════════════════════════════════════════════════
# §4  DATA LAYER
# ═══════════════════════════════════════════════════════════════════════

# RS-1.1 Phase 1: authoritative timeframe->seconds map for validation.
# Values match multi_symbol.py's TIMEFRAME_SECONDS exactly (that file's own
# comment calls it "the single source of truth _CandleGate uses"). Kept as
# a separate module-level dict here, not an import, because multi_symbol.py
# imports quantex_engine.py (not the reverse) -- importing back would be
# circular. Phase 6 addresses reducing this duplication safely; Phase 1's
# job is only to make DataValidator.validate() timeframe-aware without
# touching multi_symbol.py.
TIMEFRAME_SECONDS: Dict[str, int] = {
    "1m": 60, "5m": 300, "15m": 900, "30m": 1800,
    "1h": 3600, "4h": 14400, "1d": 86400,
}


# Set by MultiSymbolScanner.stop() so a worker blocked in DataFetcher's retry
# back-off wakes immediately instead of sleeping out cfg["retry_delay_sec"].
# Cleared again once shutdown finishes, so standalone fetchers are unaffected.
SHUTDOWN_EVENT = threading.Event()


class DataValidator:
    @staticmethod
    def validate(df: Optional[pd.DataFrame], name: str = "",
                 timeframe: str = "1h") -> Tuple[bool, str]:
        if df is None or len(df) == 0:
            return False, f"{name}: empty"
        needed = {"open","high","low","close","volume"}
        if needed - set(df.columns):
            return False, f"{name}: missing columns"
        for col in ("open", "high", "low", "close", "volume"):
            try:
                vals = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=float)
            except Exception:
                return False, f"{name}: non-numeric {col}"
            if not np.isfinite(vals).all():
                return False, f"{name}: non-finite values in {col}"
            if col != "volume" and (vals <= 0).any():
                return False, f"{name}: non-positive values in {col}"
            if col == "volume" and (vals < 0).any():
                return False, f"{name}: negative volume"
        if (df["high"] < df["low"]).any():
            return False, f"{name}: high<low"
        if (df["high"] < df[["open", "close"]].max(axis=1)).any():
            return False, f"{name}: high < max(open, close)"
        if (df["low"] > df[["open", "close"]].min(axis=1)).any():
            return False, f"{name}: low > min(open, close)"
        if len(df) < 50:
            return False, f"{name}: too few rows ({len(df)})"
        if isinstance(df.index, pd.DatetimeIndex):
            if not df.index.is_monotonic_increasing:
                return False, f"{name}: non-monotonic timestamp index"
            try:
                last = df.index[-1]
                if last.tzinfo is not None:
                    last = last.tz_localize(None)
                age = (pd.Timestamp.utcnow().tz_localize(None) - last).total_seconds()
                interval = TIMEFRAME_SECONDS.get(timeframe, 3600)
                threshold = max(interval * 3, 900)
                if age > threshold:
                    return False, f"{name}: stale ({age/3600:.2f}h, threshold={threshold/3600:.2f}h @ {timeframe})"
            except Exception as _load_exc:
                log.debug(f"DataValidator: staleness check computation failed ({_load_exc}); "
                         f"skipping this candle-age check")
        return True, "ok"


class DataFetcher:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self._cache: Dict[str, pd.DataFrame] = {}
        self._ex = None
        self._init_error: Optional[str] = None       # RS-1.1 Phase 3
        self._init_error_type: Optional[str] = None   # RS-1.1 Phase 3: "config" | "unknown"
        self._last_fetch_error: Optional[str] = None       # RS-1.1 Phase 8
        self._last_fetch_error_type: Optional[str] = None   # RS-1.1 Phase 8: "auth"|"config"|"network"|"exchange_error"|"unknown"
        if CCXT_OK:
            self._init_ex()

    def _init_ex(self):
        try:
            cls = getattr(ccxt, self.cfg.get("exchange", "binance"))
        except AttributeError:
            self._init_error = f"Unknown exchange id: {self.cfg.get('exchange','binance')!r}"
            self._init_error_type = "config"
            log.error(f"Exchange init failed (config): {self._init_error}")
            return
        try:
            opts: dict = {"enableRateLimit": True}
            # Paper/public mode must not depend on, or even pass, private
            # credentials.  This keeps a credential-bearing environment
            # unable to turn a read-only data client into an authenticated
            # client while the execution engine remains in paper mode.
            if self.cfg.get("api_key") and not self.cfg.get("dry_run", True):
                opts["apiKey"]  = self.cfg["api_key"]
                opts["secret"]  = self.cfg["api_secret"]
            if self.cfg.get("use_futures"):
                opts["options"] = {"defaultType": "future"}
            self._ex = cls(opts)
            data_mode = str(
                self.cfg.get(
                    "market_data_mode",
                    "testnet" if self.cfg.get("testnet") else "public",
                )
            ).strip().lower()
            if data_mode not in {"public", "testnet"}:
                self._init_error = (
                    f"Unsupported market_data_mode={data_mode!r}; "
                    "expected 'public' or 'testnet'"
                )
                self._init_error_type = "config"
                self._ex = None
                log.error(f"Exchange init failed (config): {self._init_error}")
                return
            if data_mode == "testnet":
                self._ex.set_sandbox_mode(True)
        except Exception as exc:
            # NOTE (RS-1.1 Phase 3 scope limit, confirmed by direct trace of
            # ccxt's behavior): exchange construction does not make a network
            # call, so genuine authentication/network failures do NOT surface
            # here -- only malformed-options/construction-time errors do.
            # Auth/network classification belongs in fetch()'s own exception
            # handling (the actual first live call site), which is a
            # separate, not-yet-approved change -- see PHASE3_SCOPE_NOTE.
            self._init_error = str(exc)
            self._init_error_type = "unknown"
            log.error(f"Exchange init failed: {exc}")

    def _log_fetch_diagnostics(self, df: Optional[pd.DataFrame], symbol: str,
                                timeframe: str, ok: bool, msg: str):
        """
        RS-1 Task 4 — Exchange Diagnostics.

        Purely additive: does not change fetch()'s control flow, does
        not touch DataValidator.validate() (which has exactly one call
        site — this one — confirmed before making this change). Logs
        enough detail after every validation attempt to conclusively
        answer whether a stale-candle rejection originates from the
        exchange (thin/testnet market — the real last-trade time is
        genuinely old), the validator (threshold/logic — ruled out by
        direct code trace and an empirical timezone test, see
        RS1_STABILIZATION_REPORT.md Task 4), or configuration (wrong
        exchange, testnet flag not what was assumed).
        """
        try:
            exchange_name = self.cfg.get("exchange", "binance")
            execution_mode = "PAPER" if self.cfg.get("dry_run", True) else "EXCHANGE"
            data_mode = str(
                self.cfg.get(
                    "market_data_mode",
                    "testnet" if self.cfg.get("testnet") else "public",
                )
            ).upper()
            mode = f"execution={execution_mode} market_data={data_mode}"
            now_utc = datetime.utcnow()
            if df is not None and len(df) > 0 and isinstance(df.index, pd.DatetimeIndex):
                last_ts = df.index[-1]
                last_naive = last_ts.tz_localize(None) if last_ts.tzinfo is not None else last_ts
                age_sec = (pd.Timestamp.utcnow().tz_localize(None) - last_naive).total_seconds()
                age_str, last_ts_str = f"{age_sec/3600:.2f}h", last_ts.isoformat()
            else:
                age_str, last_ts_str = "N/A", "N/A"
            # RS-1.1 Phase 1: threshold is timeframe-relative now (was a flat
            # 3.00h constant) -- compute the same way DataValidator.validate()
            # does so this log line stays truthful instead of quietly going
            # stale itself.
            threshold_h = max(TIMEFRAME_SECONDS.get(timeframe, 3600) * 3, 900) / 3600
            (log.info if ok else log.warning)(
                f"FetchDiagnostics[{symbol}:{timeframe}] exchange={exchange_name} "
                f"mode={mode} last_candle={last_ts_str} now_utc={now_utc.isoformat()} "
                f"age={age_str} stale_threshold={threshold_h:.2f}h validate_ok={ok} validate_msg={msg}"
            )
        except Exception as exc:
            log.debug(f"FetchDiagnostics logging failed (non-fatal, diagnostics-only): {exc}")

    def fetch(self, symbol: str, timeframe: str, limit: int) -> Optional[pd.DataFrame]:
        for attempt in range(1, self.cfg["max_retries"] + 1):
            try:
                df = self._raw_fetch(symbol, timeframe, limit)
                ok, msg = DataValidator.validate(df, f"{symbol}:{timeframe}", timeframe=timeframe)
                self._log_fetch_diagnostics(df, symbol, timeframe, ok, msg)  # RS-1 Task 4
                if ok:
                    self._cache[f"{symbol}:{timeframe}"] = df
                    return df
                log.warning(f"Validate fail attempt {attempt}: {msg}")
            except Exception as exc:
                # RS-1.1 Phase 8: classification only -- same except clause,
                # same exception object, same retry loop, same delay. The
                # isinstance checks below run AFTER the catch and change
                # nothing about what gets caught or what happens next.
                # Guarded by CCXT_OK: if ccxt failed to import, the name
                # `ccxt` is never bound at module level, so referencing
                # ccxt.AuthenticationError etc. here would itself raise a
                # NameError -- classification degrades to "unknown" in that
                # case instead of crashing a mode setup_check.py already
                # treats as a supported (if reduced) degraded state.
                err_type = "unknown"
                if CCXT_OK:
                    if isinstance(exc, ccxt.AuthenticationError):
                        err_type = "auth"
                    elif isinstance(exc, ccxt.BadSymbol):
                        err_type = "config"
                    elif isinstance(exc, ccxt.NetworkError):
                        err_type = "network"
                    elif isinstance(exc, ccxt.ExchangeError):
                        err_type = "exchange_error"
                self._last_fetch_error = str(exc)
                self._last_fetch_error_type = err_type
                log.warning(f"Fetch attempt {attempt} [{err_type}]: {exc}")
                # Interruptible back-off: same per-attempt delay as before, but
                # a scanner stop() wakes it immediately and abandons the retries.
                if SHUTDOWN_EVENT.wait(self.cfg.get("retry_delay_sec", 30)):
                    log.info(f"Fetch {symbol}:{timeframe}: shutdown requested - abandoning retries")
                    return None
        key = f"{symbol}:{timeframe}"
        if key in self._cache:
            # RS-1 Task 4: the cache-fallback branch — logged distinctly
            # from a fresh-fetch staleness rejection, so log analysis can
            # tell the two failure modes apart (a genuinely stale fresh
            # fetch vs. falling back to old cached data after exhausting
            # retries) rather than conflating them.
            cached_df = self._cache[key]
            cache_age = "N/A"
            try:
                if len(cached_df) > 0 and isinstance(cached_df.index, pd.DatetimeIndex):
                    last_naive = (cached_df.index[-1].tz_localize(None)
                                  if cached_df.index[-1].tzinfo is not None
                                  else cached_df.index[-1])
                    cache_age = f"{(pd.Timestamp.utcnow().tz_localize(None) - last_naive).total_seconds()/3600:.2f}h"
            except Exception:
                pass
            # RS-1.1 Phase 2: the cache was fresh WHEN STORED (it only ever
            # gets written after passing validate() on line 343), but time
            # has passed since then -- possibly a long time, if every
            # fresh-fetch attempt has been failing for a while. Re-run the
            # exact same timeframe-aware validate() against the cached data
            # AS OF NOW before trusting it, instead of returning it
            # unconditionally. This is the same check applied to the same
            # data at a later moment -- not new validation logic.
            cache_ok, cache_msg = DataValidator.validate(
                cached_df, f"{key} (cached)", timeframe=timeframe)
            if not cache_ok:
                log.warning(f"Cache-fallback REJECTED for {key} | cached_candle_age={cache_age} "
                            f"| cached data no longer passes validation: {cache_msg} "
                            f"| all {self.cfg['max_retries']} fresh-fetch attempts also failed")
                return None
            log.warning(f"Using cached {key} | cached_candle_age={cache_age} "
                       f"| all {self.cfg['max_retries']} fresh-fetch attempts failed")
            return cached_df
        return None

    def _raw_fetch(self, symbol: str, timeframe: str, limit: int) -> pd.DataFrame:
        if not CCXT_OK or self._ex is None:
            raise RuntimeError("ccxt unavailable")
        raw = self._ex.fetch_ohlcv(symbol, timeframe, limit=limit)
        df  = pd.DataFrame(raw, columns=["timestamp","open","high","low","close","volume"])
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
        df.set_index("timestamp", inplace=True)
        df = df.astype(float)
        df = df[~df.index.duplicated(keep="last")]
        df.sort_index(inplace=True)
        return df

    def fetch_latest_observation(self, symbol: str, timeframe: str) -> dict:
        """
        ONE fresh, read-only OHLCV request used to observe the market price
        at the effective fill time of a simulated entry delay (RC2, F-02).
        Deliberately NOT fetch(): no retry back-off and, crucially, no
        stale-cache fallback -- an old cached price must never pass as a
        post-delay observation. Raises on any failure; the caller rejects
        the simulated entry.
        """
        df = self._raw_fetch(symbol, timeframe, 3)
        if df is None or len(df) == 0:
            raise RuntimeError(f"empty post-delay observation for {symbol}:{timeframe}")
        price = float(df.iloc[-1]["close"])
        if not np.isfinite(price) or price <= 0:
            raise ValueError(f"invalid post-delay price {price!r} for {symbol}:{timeframe}")
        return {"price": price, "candle_ts": df.index[-1],
                "fetched_at": datetime.now(timezone.utc).isoformat()}

    def _drop_forming_mtf_candle(self, df: Optional[pd.DataFrame], timeframe: str,
                                 close_buffer_sec: int = 5) -> Optional[pd.DataFrame]:
        """
        DEFECT-1 fix (pretraining integrity gate audit): the primary
        timeframe's data is protected against a still-forming last
        candle by multi_symbol.py's _CandleGate, applied in
        SymbolWorker._evaluate_locked() before any processing. MTF
        data (15m/4h context, fetched via fetch_mtf() below) went
        through DataValidator.validate() only, which checks candle AGE
        against a staleness ceiling (too OLD) -- it has no logic for
        the opposite failure mode (too RECENT / still forming), so a
        forming HTF candle could reach MTFAnalyzer's confluence scoring
        and its up-to-40%% live signal penalty undetected.

        This reproduces _CandleGate.enforce()'s exact closed-candle
        test (same close_buffer_sec default, same close-time math:
        a candle opening at t covers [t, t+interval) and is only
        decision-ready once now_utc >= t+interval+buffer) directly
        here in DataFetcher, rather than importing _CandleGate itself
        from multi_symbol.py -- that module already imports THIS one
        (quantex_engine as qe), so importing the other way would be
        circular. _CandleGate itself and its existing, already-verified
        primary-timeframe usage are completely untouched by this fix.
        """
        if df is None or len(df) == 0:
            return df
        interval_sec = TIMEFRAME_SECONDS.get(timeframe)
        if interval_sec is None:
            log.warning(f"_drop_forming_mtf_candle: unknown timeframe "
                       f"'{timeframe}' -- dropping last candle defensively")
            return df.iloc[:-1]
        last_open = df.index[-1]
        if last_open.tzinfo is None:
            last_open = last_open.tz_localize("UTC")
        close_time = last_open + timedelta(seconds=interval_sec)
        now_utc    = datetime.now(timezone.utc)
        if now_utc < close_time + timedelta(seconds=close_buffer_sec):
            return df.iloc[:-1]
        return df

    def fetch_mtf(self, symbol: str, tfs: List[str], limit: int = 400) -> Dict[str, Optional[pd.DataFrame]]:
        return {tf: self._drop_forming_mtf_candle(self.fetch(symbol, tf, limit), tf)
               for tf in tfs}

    def fetch_funding(self, symbol: str) -> Optional[dict]:
        if not CCXT_OK or self._ex is None:
            return None
        try:
            fs = symbol + ":USDT"
            fr = self._ex.fetch_funding_rate(fs)
            return {"rate": float(fr.get("fundingRate", 0)), "ts": fr.get("timestamp")}
        except Exception:
            return None

    def fetch_oi(self, symbol: str) -> Optional[dict]:
        if not CCXT_OK or self._ex is None:
            return None
        try:
            fs = symbol + ":USDT"
            oi = self._ex.fetch_open_interest(fs)
            return {"open_interest": float(oi.get("openInterest", 0))}
        except Exception:
            return None


# ═══════════════════════════════════════════════════════════════════════
# §5  FEATURE ENGINE  — 40+ indicators, trend/momentum/vol/volume/session
# ═══════════════════════════════════════════════════════════════════════
class FeatureEngine:
    def build(self, df: pd.DataFrame) -> pd.DataFrame:
        self.last_latest_candle_dropped = False
        if df is None or len(df) == 0:
            return pd.DataFrame() if df is None else df.copy()
        source_latest_ts = df.index[-1]
        df = df.copy()
        df = self._trend(df)
        df = self._momentum(df)
        df = self._volatility(df)
        df = self._volume(df)
        df = self._session(df)
        df = self._structure(df)
        df.dropna(inplace=True)
        if len(df) == 0 or df.index[-1] != source_latest_ts:
            self.last_latest_candle_dropped = True
            log.warning(
                f"FeatureEngine.build: latest source candle {source_latest_ts} dropped by dropna; refusing stale trailing row"
            )
            return df.iloc[0:0]
        return df

    def _trend(self, df):
        if TA_OK:
            df["ema20"]  = EMAIndicator(df["close"], window=20).ema_indicator()
            df["ema50"]  = EMAIndicator(df["close"], window=50).ema_indicator()
            df["ema200"] = EMAIndicator(df["close"], window=200).ema_indicator()
        else:
            df["ema20"]  = df["close"].ewm(span=20).mean()
            df["ema50"]  = df["close"].ewm(span=50).mean()
            df["ema200"] = df["close"].ewm(span=200).mean()
        df["price_vs_ema20"]  = (df["close"] - df["ema20"])  / df["ema20"].replace(0, np.nan)
        df["price_vs_ema50"]  = (df["close"] - df["ema50"])  / df["ema50"].replace(0, np.nan)
        df["price_vs_ema200"] = (df["close"] - df["ema200"]) / df["ema200"].replace(0, np.nan)
        df["ema_bullish"] = ((df["ema20"] > df["ema50"]) & (df["ema50"] > df["ema200"])).astype(int)
        df["ema_bearish"] = ((df["ema20"] < df["ema50"]) & (df["ema50"] < df["ema200"])).astype(int)
        df["ema20_slope"] = df["ema20"].diff(3) / df["ema20"].shift(3).replace(0, np.nan)
        return df

    def _momentum(self, df):
        if TA_OK:
            df["rsi"] = RSIIndicator(df["close"], window=14).rsi()
            m = MACD(df["close"], window_slow=26, window_fast=12, window_sign=9)
            df["macd_hist"]  = m.macd_diff()
            df["macd_line"]  = m.macd()
            df["macd_sig"]   = m.macd_signal()
        else:
            delta = df["close"].diff()
            gain  = delta.clip(lower=0).rolling(14).mean()
            loss  = (-delta.clip(upper=0)).rolling(14).mean()
            rs    = gain / loss.replace(0, np.nan)
            df["rsi"] = 100 - (100 / (1 + rs))
            e12 = df["close"].ewm(span=12).mean()
            e26 = df["close"].ewm(span=26).mean()
            df["macd_line"] = e12 - e26
            df["macd_sig"]  = df["macd_line"].ewm(span=9).mean()
            df["macd_hist"] = df["macd_line"] - df["macd_sig"]
        df["rsi_oversold"]   = (df["rsi"] < 35).astype(int)
        df["rsi_overbought"] = (df["rsi"] > 65).astype(int)
        df["rsi_score"]      = ((df["rsi"] - 50) * 2).clip(-100, 100)
        df["macd_bull_cross"]= ((df["macd_hist"] > 0) & (df["macd_hist"].shift(1) <= 0)).astype(int)
        df["macd_bear_cross"]= ((df["macd_hist"] < 0) & (df["macd_hist"].shift(1) >= 0)).astype(int)
        df["returns_1"]  = df["close"].pct_change(1)
        df["returns_3"]  = df["close"].pct_change(3)
        df["returns_10"] = df["close"].pct_change(10)
        return df

    def _volatility(self, df):
        if TA_OK:
            df["atr14"] = AverageTrueRange(df["high"], df["low"], df["close"], window=14).average_true_range()
            bb = BollingerBands(df["close"], window=20, window_dev=2)
            df["bb_width"]    = (bb.bollinger_hband() - bb.bollinger_lband()) / df["close"].replace(0, np.nan)
            df["bb_position"] = (df["close"] - bb.bollinger_lband()) / (bb.bollinger_hband() - bb.bollinger_lband()).replace(0, np.nan)
        else:
            hl  = df["high"] - df["low"]
            hc  = (df["high"] - df["close"].shift()).abs()
            lc  = (df["low"]  - df["close"].shift()).abs()
            tr  = pd.concat([hl, hc, lc], axis=1).max(axis=1)
            df["atr14"] = tr.rolling(14).mean()
            std20 = df["close"].rolling(20).std()
            ma20  = df["close"].rolling(20).mean()
            df["bb_width"]    = 2 * std20 / ma20.replace(0, np.nan)
            df["bb_position"] = (df["close"] - (ma20 - 2*std20)) / (4 * std20).replace(0, np.nan)
        df["atr_pct"]        = df["atr14"] / df["close"].replace(0, np.nan)
        df["atr_ma20"]       = df["atr14"].rolling(20).mean()
        df["atr_ratio"]      = df["atr14"] / df["atr_ma20"].replace(0, np.nan)
        df["vol_expanding"]  = (df["atr14"] > df["atr_ma20"]).astype(int)
        df["vol_compressing"]= (df["atr14"] < df["atr_ma20"] * 0.7).astype(int)
        df["candle_body"]    = (df["close"] - df["open"]).abs()
        df["candle_range"]   = df["high"] - df["low"]
        df["upper_wick"]     = df["high"] - df[["close","open"]].max(axis=1)
        df["lower_wick"]     = df[["close","open"]].min(axis=1) - df["low"]
        df["body_ratio"]     = df["candle_body"] / df["candle_range"].replace(0, np.nan)
        df["is_bullish"]     = (df["close"] > df["open"]).astype(int)
        return df

    def _volume(self, df):
        df["vol_ma20"]    = df["volume"].rolling(20).mean()
        df["vol_ratio"]   = df["volume"] / df["vol_ma20"].replace(0, np.nan)
        df["vol_spike"]   = (df["volume"] > df["vol_ma20"] * 2.0).astype(int)
        df["vol_strong"]  = (df["volume"] > df["vol_ma20"] * 1.5).astype(int)
        df["buy_vol"]     = df["volume"] * df["is_bullish"]
        df["sell_vol"]    = df["volume"] * (1 - df["is_bullish"])
        vs10 = df["volume"].rolling(10).sum().replace(0, np.nan)
        df["buy_pressure"]= df["buy_vol"].rolling(10).sum() / vs10
        return df

    def _session(self, df):
        if isinstance(df.index, pd.DatetimeIndex):
            df["hour"]       = df.index.hour
            df["day_of_week"]= df.index.dayofweek
        else:
            df["hour"] = 12; df["day_of_week"] = 0
        df["session_asian"]  = df["hour"].between(0, 7).astype(int)
        df["session_london"] = df["hour"].between(7, 12).astype(int)
        df["session_ny"]     = df["hour"].between(13, 20).astype(int)
        df["london_open"]    = df["hour"].between(7, 9).astype(int)
        df["ny_open"]        = df["hour"].between(13, 15).astype(int)
        df["is_weekend"]     = (df["day_of_week"] >= 5).astype(int)
        return df

    def _structure(self, df):
        df["high_20"]        = df["high"].rolling(20).max()
        df["low_20"]         = df["low"].rolling(20).min()
        df["high_50"]        = df["high"].rolling(50).max()
        df["low_50"]         = df["low"].rolling(50).min()
        rng = (df["high_20"] - df["low_20"]).replace(0, np.nan)
        df["range_position"] = (df["close"] - df["low_20"]) / rng
        df["dist_from_high"] = (df["high_20"] - df["close"]) / df["close"].replace(0, np.nan)
        df["dist_from_low"]  = (df["close"]   - df["low_20"]) / df["close"].replace(0, np.nan)
        return df


# ═══════════════════════════════════════════════════════════════════════
# §6  REGIME DETECTION  — probabilistic, with transition risk scoring
# ═══════════════════════════════════════════════════════════════════════
class RegimeEngine:
    def detect(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        if TA_OK:
            adx_obj      = ADXIndicator(df["high"], df["low"], df["close"], window=14)
            df["adx"]    = adx_obj.adx()
            df["adx_pos"]= adx_obj.adx_pos()
            df["adx_neg"]= adx_obj.adx_neg()
        else:
            df["adx"]    = df.get("atr_ratio", pd.Series(1.0, index=df.index)) * 20
            df["adx_pos"]= df["adx"] * df.get("ema_bullish", 0.5)
            df["adx_neg"]= df["adx"] * df.get("ema_bearish", 0.5)
        df["adx_bullish"] = (df["adx_pos"] > df["adx_neg"]).astype(int)
        df["adx_bearish"] = (df["adx_neg"] > df["adx_pos"]).astype(int)
        atr_r = df.get("atr_ratio", pd.Series(1.0, index=df.index))
        conditions = [atr_r > 1.5, (df["adx"] > 25) & atr_r.between(0.8, 1.5), df["adx"] < 20]
        choices    = ["volatile", "trend", "range"]
        df["regime"] = np.select(conditions, choices, default="caution")
        df["regime_trend_score"]    = ((df["adx"] - 15) / 30).clip(0, 1) * 100
        df["regime_volatile_score"] = ((atr_r - 1.0) / 1.5).clip(0, 1) * 100
        df["regime_range_score"]    = (1 - ((df["adx"] - 10) / 20).clip(0, 1)) * 100
        smap = {"trend": 3, "volatile": 2, "range": 1, "caution": 0}
        df["regime_score"]         = df["regime"].map(smap)
        df["regime_allows_trade"]  = df["regime"].isin(["trend", "volatile"]).astype(int)
        df["transition_risk"]      = self._transition_risk(df)
        return df

    def _transition_risk(self, df: pd.DataFrame) -> pd.Series:
        risk = pd.Series(0.0, index=df.index)
        if "adx" in df.columns:
            sl = df["adx"].diff(3)
            risk += (((df["adx"] > 25) & (sl < -1.5)) * 25).astype(float)
            risk += (((df["adx"] < 20) & (sl >  1.5)) * 20).astype(float)
        if "vol_compressing" in df.columns and "vol_expanding" in df.columns:
            was = df["vol_compressing"].rolling(5).sum() >= 3
            now = df["vol_expanding"] == 1
            risk += ((was & now) * 25).astype(float)
        if "rsi" in df.columns and len(df) > 20:
            pu = df["close"] > df["close"].shift(10)
            rd = df["rsi"]   < df["rsi"].shift(10)
            pl = df["close"] < df["close"].shift(10)
            ru = df["rsi"]   > df["rsi"].shift(10)
            risk += ((pu & rd) * 20).astype(float)
            risk += ((pl & ru) * 20).astype(float)
        return risk.clip(0, 100)


# ═══════════════════════════════════════════════════════════════════════
# §7  SMC ENGINE  — BOS/CHOCH scored, FVG quality, OB grading, sweeps
# ═══════════════════════════════════════════════════════════════════════
class SMCEngine:
    def detect(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        df = self._swings(df)
        df = self._bos_choch(df)
        df = self._fvg(df)
        df = self._order_blocks(df)
        df = self._sweeps(df)
        df = self._score(df)
        return df

    def _swings(self, df, w=5):
        df["swing_high"]      = df["high"].rolling(w*2+1, center=True).max()
        df["swing_low"]       = df["low"].rolling(w*2+1, center=True).min()
        df["prev_swing_high"] = df["swing_high"].shift(w+1)
        df["prev_swing_low"]  = df["swing_low"].shift(w+1)
        return df

    def _bos_choch(self, df):
        df["bos_bull"] = ((df["close"] > df["prev_swing_high"]) &
                          (df["close"].shift(1) <= df["prev_swing_high"])).astype(int)
        df["bos_bear"] = ((df["close"] < df["prev_swing_low"]) &
                          (df["close"].shift(1) >= df["prev_swing_low"])).astype(int)
        df["choch_bull"] = (df["bos_bull"].astype(bool) & (df["ema20"] < df["ema50"])).astype(int)
        df["choch_bear"] = (df["bos_bear"].astype(bool) & (df["ema20"] > df["ema50"])).astype(int)
        atr_safe = df["atr14"].replace(0, np.nan)
        df["bos_bull_strength"] = np.where(
            df["bos_bull"]==1, ((df["close"]-df["prev_swing_high"])/atr_safe).clip(0,5)*20, 0.0)
        df["bos_bear_strength"] = np.where(
            df["bos_bear"]==1, ((df["prev_swing_low"]-df["close"])/atr_safe).clip(0,5)*20, 0.0)
        return df

    def _fvg(self, df):
        avg_body = df["candle_body"].rolling(20).mean()
        strong   = df["candle_body"] > avg_body
        df["fvg_bull"] = ((df["low"] > df["high"].shift(2)) & strong).astype(int)
        df["fvg_bear"] = ((df["high"] < df["low"].shift(2)) & strong).astype(int)
        for top, bot, mask in [
            ("fvg_bull_top","fvg_bull_bot", df["fvg_bull"]==1),
            ("fvg_bear_top","fvg_bear_bot", df["fvg_bear"]==1),
        ]:
            if "bull" in top:
                df[top] = np.where(mask, df["low"],          np.nan)
                df[bot] = np.where(mask, df["high"].shift(2), np.nan)
            else:
                df[top] = np.where(mask, df["low"].shift(2),  np.nan)
                df[bot] = np.where(mask, df["high"],          np.nan)
            df[top] = df[top].ffill(); df[bot] = df[bot].ffill()
        df["in_bull_fvg"] = df["close"].between(
            df["fvg_bull_bot"].fillna(-np.inf), df["fvg_bull_top"].fillna(np.inf)).astype(int)
        df["in_bear_fvg"] = df["close"].between(
            df["fvg_bear_bot"].fillna(-np.inf), df["fvg_bear_top"].fillna(np.inf)).astype(int)
        atr_s = df["atr14"].replace(0, np.nan)
        df["fvg_bull_quality"] = np.where(
            df["fvg_bull"]==1, ((df["low"]-df["high"].shift(2))/atr_s).clip(0,3)*33, 0.0)
        df["fvg_bear_quality"] = np.where(
            df["fvg_bear"]==1, ((df["low"].shift(2)-df["high"])/atr_s).clip(0,3)*33, 0.0)
        return df

    def _order_blocks(self, df):
        avg  = df["candle_body"].rolling(20).mean()
        big  = df["candle_body"] > avg * 1.5
        df["ob_bull"] = ((df["is_bullish"].shift(1)==0) & (df["is_bullish"]==1) & big & (df["vol_ratio"]>1.3)).astype(int)
        df["ob_bear"] = ((df["is_bullish"].shift(1)==1) & (df["is_bullish"]==0) & big & (df["vol_ratio"]>1.3)).astype(int)
        for hi, lo, mask in [
            ("ob_bull_hi","ob_bull_lo", df["ob_bull"]==1),
            ("ob_bear_hi","ob_bear_lo", df["ob_bear"]==1),
        ]:
            df[hi] = np.where(mask, df["high"].shift(1), np.nan)
            df[lo] = np.where(mask, df["low"].shift(1),  np.nan)
            df[hi] = df[hi].ffill(); df[lo] = df[lo].ffill()
        df["at_bull_ob"] = df["close"].between(
            df["ob_bull_lo"].fillna(-np.inf), df["ob_bull_hi"].fillna(np.inf)).astype(int)
        df["at_bear_ob"] = df["close"].between(
            df["ob_bear_lo"].fillna(-np.inf), df["ob_bear_hi"].fillna(np.inf)).astype(int)
        return df

    def _sweeps(self, df):
        df["liq_sweep_bull"] = (
            (df["low"]  < df["prev_swing_low"]) &
            (df["close"]> df["prev_swing_low"]) &
            (df["lower_wick"] > df["candle_body"])).astype(int)
        df["liq_sweep_bear"] = (
            (df["high"] > df["prev_swing_high"]) &
            (df["close"]< df["prev_swing_high"]) &
            (df["upper_wick"] > df["candle_body"])).astype(int)
        return df

    def _score(self, df):
        bull = (df["bos_bull"]*20 + df["choch_bull"]*20 + df["in_bull_fvg"]*15 +
                df["at_bull_ob"]*20 + df["liq_sweep_bull"]*15 +
                df["bos_bull_strength"].clip(0,10)).clip(0,100)
        bear = (df["bos_bear"]*20 + df["choch_bear"]*20 + df["in_bear_fvg"]*15 +
                df["at_bear_ob"]*20 + df["liq_sweep_bear"]*15 +
                df["bos_bear_strength"].clip(0,10)).clip(0,100)
        df["smc_bull_score"] = bull
        df["smc_bear_score"] = bear
        df["smc_net_score"]  = bull - bear
        df["smc_signal"]     = np.sign(df["smc_net_score"]).astype(int)
        return df


# ═══════════════════════════════════════════════════════════════════════
# §8  ADVANCED MARKET INTELLIGENCE
# Funding rates, open interest, momentum exhaustion, volatility regimes
# Falls back gracefully when external data is unavailable
# ═══════════════════════════════════════════════════════════════════════
class MarketIntelligence:
    def analyze(self, df: pd.DataFrame,
                funding: Optional[dict] = None,
                oi:      Optional[dict] = None) -> dict:
        result = {
            "funding_signal": 0, "funding_rate": None,
            "oi_signal": 0, "oi_trend": "unknown",
            "exhaustion_signal": 0, "vol_regime": "normal",
            "intel_confidence": 0.0, "intel_notes": [],
        }
        signals, weights = [], []

        # ── Funding rate ───────────────────────────────────────────
        if funding and "rate" in funding:
            r = float(funding["rate"])
            result["funding_rate"] = r
            if r > 0.0008:
                result["funding_signal"] = -1
                signals.append(-1); weights.append(25)
                result["intel_notes"].append(f"Funding {r*100:.3f}%: crowded longs → bear pressure")
            elif r < -0.0003:
                result["funding_signal"] = 1
                signals.append(1); weights.append(25)
                result["intel_notes"].append(f"Funding {r*100:.3f}%: crowded shorts → bull pressure")
            elif abs(r) < 0.0002:
                result["intel_notes"].append(f"Funding neutral {r*100:.4f}%")

        # ── Open interest ──────────────────────────────────────────
        if oi and "open_interest" in oi:
            result["oi_trend"] = "available"
            result["intel_notes"].append(f"OI: {float(oi['open_interest']):,.0f}")

        # ── Momentum exhaustion (from df) ──────────────────────────
        if len(df) >= 20 and "rsi" in df.columns:
            row      = df.iloc[-1]
            rsi_now  = float(row.get("rsi", 50))
            c20      = df["close"].iloc[-20:]
            r20      = df["rsi"].iloc[-20:]
            p_hi     = float(c20.iloc[-1]) > float(c20.quantile(0.90))
            p_lo     = float(c20.iloc[-1]) < float(c20.quantile(0.10))
            r_below  = rsi_now < float(r20.mean()) - 3
            r_above  = rsi_now > float(r20.mean()) + 3
            if p_hi and r_below:
                result["exhaustion_signal"] = -1
                signals.append(-1); weights.append(20)
                result["intel_notes"].append("Bearish divergence: new price high, RSI declining")
            elif p_lo and r_above:
                result["exhaustion_signal"] = 1
                signals.append(1); weights.append(20)
                result["intel_notes"].append("Bullish divergence: new price low, RSI recovering")

            # Volatility regime
            ar = float(row.get("atr_ratio", 1.0))
            if ar > 2.0:
                result["vol_regime"] = "explosive"
                result["intel_notes"].append(f"Explosive vol (ATR {ar:.1f}x avg)")
            elif ar < 0.6:
                result["vol_regime"] = "compressed"
                result["intel_notes"].append(f"Vol compressed (ATR {ar:.1f}x avg) — breakout risk")

        if signals and weights:
            net = sum(s*w for s,w in zip(signals,weights)) / sum(weights)
            result["intel_confidence"] = round(abs(net)*100, 1)

        return result


# ═══════════════════════════════════════════════════════════════════════
# §9  MULTI-TIMEFRAME ANALYZER
# H4 trend context, H1 structure, M15 confirmation
# Disagreement penalty applied when timeframes conflict
# ═══════════════════════════════════════════════════════════════════════
class MTFAnalyzer:
    def __init__(self, cfg: dict):
        self.cfg  = cfg
        self.feat = FeatureEngine()
        self.reg  = RegimeEngine()
        self.smc  = SMCEngine()

    def analyze(self, mtf_data: Dict[str, Optional[pd.DataFrame]]) -> dict:
        weights    = self.cfg.get("mtf_weights", {"4h":0.50,"1h":0.35,"15m":0.15})
        tf_results = {}
        for tf, df_raw in mtf_data.items():
            if df_raw is None or len(df_raw) < 100:
                tf_results[tf] = {"direction":0,"score":0,"regime":"unknown","valid":False}
                continue
            try:
                df = self.feat.build(df_raw)
                df = self.reg.detect(df)
                df = self.smc.detect(df)
                tf_results[tf] = self._score_tf(df, tf)
            except Exception as exc:
                log.warning(f"MTF {tf}: {exc}")
                tf_results[tf] = {"direction":0,"score":0,"regime":"unknown","valid":False}
        return self._confluence(tf_results, weights)

    def _score_tf(self, df: pd.DataFrame, tf: str) -> dict:
        row    = df.iloc[-1]
        regime = str(row.get("regime","unknown"))
        bull = (float(row.get("smc_bull_score",0))*0.4 +
                float(max(0, row.get("rsi_score",0)))*0.3 +
                float(row.get("ema_bullish",0))*30)
        bear = (float(row.get("smc_bear_score",0))*0.4 +
                float(max(0,-row.get("rsi_score",0)))*0.3 +
                float(row.get("ema_bearish",0))*30)
        direction = 1 if bull > bear+10 else (-1 if bear > bull+10 else 0)
        return {
            "direction": direction, "score": min(max(bull,bear),100),
            "regime": regime, "bull": round(bull,1), "bear": round(bear,1),
            "adx": float(row.get("adx",0)), "rsi": float(row.get("rsi",50)),
            "valid": True,
        }

    def _confluence(self, tf_results: dict, weights: dict) -> dict:
        valid = {tf:r for tf,r in tf_results.items() if r.get("valid")}
        if not valid:
            return {"direction":0,"confluence_score":0,"agreement":0,
                    "penalty":0,"htf_bias":0,"tf_detail":tf_results}
        tot_w  = sum(weights.get(tf,0.33) for tf in valid)
        w_dir  = sum(r["direction"]*weights.get(tf,0.33) for tf,r in valid.items()) / max(tot_w,1)
        w_scr  = sum(r["score"]   *weights.get(tf,0.33) for tf,r in valid.items()) / max(tot_w,1)
        dirs   = [r["direction"] for r in valid.values()]
        agree  = max(dirs.count(1),dirs.count(-1)) / len(dirs) if dirs else 0
        penalty= max(0, (1-agree)*30) if agree < 0.6 else 0
        final_s= max(0, w_scr - penalty)
        final_d= 1 if w_dir > 0.2 else (-1 if w_dir < -0.2 else 0)
        htf    = tf_results.get("4h",{}).get("direction",0)
        # HTF bias filter: if H4 says one direction and signal says opposite, penalise
        if htf != 0 and final_d != 0 and htf != final_d:
            final_s *= 0.6   # 40% penalty for trading against H4
        return {
            "direction": final_d, "confluence_score": round(final_s,1),
            "agreement": round(agree,2), "penalty": round(penalty,1),
            "htf_bias": htf, "tf_detail": tf_results,
        }


# ═══════════════════════════════════════════════════════════════════════
# §10  META MODEL — XGBoost + RF ensemble, walk-forward, drift detection
# ═══════════════════════════════════════════════════════════════════════
FEATURE_COLS = [
    "price_vs_ema20","price_vs_ema50","price_vs_ema200",
    "ema_bullish","ema_bearish","ema20_slope",
    "rsi","rsi_score","rsi_oversold","rsi_overbought",
    "macd_hist","macd_bull_cross","macd_bear_cross",
    "returns_1","returns_3","returns_10",
    "atr_pct","atr_ratio","vol_expanding","vol_compressing",
    "body_ratio","upper_wick","lower_wick",
    "vol_ratio","vol_spike","vol_strong","buy_pressure",
    "hour","session_london","session_ny","ny_open","is_weekend",
    "range_position","dist_from_high","dist_from_low",
    "adx","regime_score",
    "smc_bull_score","smc_bear_score","smc_net_score",
    "bos_bull","bos_bear","in_bull_fvg","in_bear_fvg",
    "liq_sweep_bull","liq_sweep_bear",
]


# ═══════════════════════════════════════════════════════════════════════
# STAGE V — SHARED VALIDATION-INTEGRITY UTILITIES
#
# These three functions exist for exactly one reason: to make it
# structurally impossible for "the model that was validated" and "the
# model that trades live" to silently diverge again. Before Stage V,
# MetaModel, EnsemblePredictionEngine, AdaptiveRegimeSwitcher, and
# WalkForwardValidationEngine each independently (a) chose their own
# model hyperparameters and (b) reported walk-forward/OOS accuracy from
# a model+scaler pair that was then discarded and refit on more/
# different data before being deployed. Every one of those classes now
# calls INTO these three functions rather than reimplementing the
# pattern locally — see CHANGELOG_STAGE_V.md Finding #2 for the full
# root-cause analysis.
# ═══════════════════════════════════════════════════════════════════════

def build_primary_estimators():
    """
    THE single canonical definition of 'what does our primary
    prediction model look like'. MetaModel and WalkForwardValidationEngine
    both call this — previously WalkForwardValidationEngine hardcoded a
    smaller, differently-configured XGBoost model inline, meaning its
    'MODEL APPROVED'/'MODEL REJECTED' verdict was never actually about
    the model that traded. Returns fresh, unfit (xgb, rf) instances
    every call.
    """
    xgb = XGBClassifier(
        n_estimators=200, max_depth=4, learning_rate=0.05,
        subsample=0.8, colsample_bytree=0.8, min_child_weight=10,
        eval_metric="logloss", verbosity=0, random_state=42)
    rf = RandomForestClassifier(
        n_estimators=150, max_depth=5, min_samples_leaf=15,
        max_features="sqrt", random_state=42, n_jobs=-1)
    return xgb, rf


def _sha256_file(path: str) -> Optional[str]:
    """SHA-256 of a file's bytes, or None if it does not exist / is unreadable."""
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def time_ordered_holdout_split(X: np.ndarray, y: np.ndarray,
                                holdout_frac: float = 0.15,
                                embargo: int = 0
                                ) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Splits time-ordered arrays into (X_train, y_train, X_holdout,
    y_holdout), where the holdout is the FINAL, most-recent
    `holdout_frac` of the data — never touched by walk-forward CV and
    never touched by the final production fit. This is what makes it
    possible to report a real, uncontaminated 'this is the accuracy of
    the exact object that is about to make live predictions' number:
    fit the deployed model on X_train/y_train only, then score it
    ONCE against X_holdout/y_holdout. Requires at least 50 holdout rows
    (raises ValueError otherwise — silently returning a near-empty,
    statistically meaningless holdout would be worse than failing
    loudly, per Stage V's 'never hide uncertainty' standard).

    embargo (pretraining integrity gate audit, DEFECT-2): every caller
    of this function labels row i as tgt[i] = 1[close[i+lookahead] >
    close[i]] BEFORE calling this split -- a forward-looking label.
    Without an embargo, the LAST training row's label is computed from
    a close price that belongs to the FIRST holdout row: one row of
    holdout-period information reaches training through the label,
    not the features. Passing embargo=lookahead drops that many rows
    off the END of the training slice (not the holdout, which keeps
    its full, statistically-checked size) so the boundary is clean.
    Defaults to 0 -- any caller that doesn't pass this explicitly gets
    byte-for-byte the same split as before this parameter existed.
    """
    n = len(X)
    n_holdout = max(1, int(n * holdout_frac))
    n_train = n - n_holdout
    if n_train < 50 or n_holdout < 50:
        raise ValueError(
            f"time_ordered_holdout_split: not enough data for a "
            f"statistically meaningful split (n={n}, would give "
            f"{n_train} train / {n_holdout} holdout — need >=50 of "
            f"each). Caller must fall back to an insufficient-data "
            f"path rather than proceed with a meaningless holdout.")
    train_end = max(0, n_train - max(0, embargo))
    return X[:train_end], y[:train_end], X[n_train:], y[n_train:]


def infer_annualization_factor(entry_times: List[datetime],
                                fallback_periods_per_year: float = 252.0
                                ) -> float:
    """
    Derives the correct Sharpe/Sortino annualization multiplier
    (sqrt(periods_per_year)) from the ACTUAL observed trade frequency,
    instead of assuming daily bars. Root cause this fixes: both
    Backtester._compute_stats() and WalkForwardValidationEngine's
    'Sharpe proxy' previously multiplied a per-trade statistic by
    sqrt(252) unconditionally, which is only correct if the strategy
    trades exactly once per calendar day. A 5-minute-timeframe strategy
    trading many times a day had its Sharpe systematically, silently
    misstated by a large factor. This function instead computes the
    real elapsed span between the first and last trade and the real
    trade count, and returns sqrt(trades_per_year) from THAT.

    Falls back to sqrt(fallback_periods_per_year) only when there are
    fewer than 2 timestamps to derive a real frequency from (e.g. a
    single-trade sample) — this fallback is logged by the caller, never
    silently substituted without the caller being able to tell.
    """
    valid = [t for t in entry_times if t is not None]
    if len(valid) < 2:
        return float(np.sqrt(fallback_periods_per_year))
    valid = sorted(valid)
    span_days = max((valid[-1] - valid[0]).total_seconds() / 86400.0, 1e-6)
    trades_per_year = len(valid) / (span_days / 365.25)
    trades_per_year = max(trades_per_year, 1e-6)
    return float(np.sqrt(trades_per_year))


def normal_cdf(x: float) -> float:
    """Standard normal CDF via math.erf (stdlib only, no scipy)."""
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def two_sample_significance(before_mean: float, before_n: int,
                            after_mean: float, after_n: int,
                            before_std: Optional[float] = None,
                            after_std: Optional[float] = None) -> dict:
    """
    STAGE V (paper-trading readiness infrastructure): a real Welch's
    t-test (unequal variance, unequal sample size) for before/after
    metric comparisons, for use anywhere in the codebase that currently
    compares two numbers with a bare fixed-threshold delta and no
    significance test — see ExperimentTracker.close_experiment().
    Falls back to a proportion-style z-test (assuming a 0-100 bounded
    metric like win rate) if before_std/after_std aren't supplied.
    """
    if before_n < 2 or after_n < 2:
        return {"status": "insufficient_data", "p_value": None, "significant": False}
    if before_std is None:
        p0 = max(min(before_mean / 100.0, 0.999), 0.001)
        before_std = math.sqrt(p0 * (1 - p0)) * 100
    if after_std is None:
        p1 = max(min(after_mean / 100.0, 0.999), 0.001)
        after_std = math.sqrt(p1 * (1 - p1)) * 100
    se = math.sqrt((before_std ** 2) / before_n + (after_std ** 2) / after_n)
    if se <= 0:
        return {"status": "degenerate", "p_value": None, "significant": False}
    t_stat = (after_mean - before_mean) / se
    p_value = 2 * (1 - normal_cdf(abs(t_stat)))
    return {"status": "complete", "t_statistic": round(t_stat, 3),
            "p_value": round(max(p_value, 1e-10), 5),
            "significant": p_value < 0.05,
            "delta": round(after_mean - before_mean, 4)}


class MetaModel:
    def __init__(self, model_dir: str = "models"):
        model_dir         = state_path(model_dir)
        self.model_dir    = model_dir
        self.trained      = False
        self.scaler       = None
        self.xgb          = None
        self.rf           = None
        self._call_count  = 0
        self._recent_acc: List[float] = []
        self._recent_holdout_acc: List[float] = []   # STAGE V: track the metric that actually matters
        # Phase A: calibration + feature selection
        self.calibrator   = ProbabilityCalibrator()
        self.feat_selector = FeatureSelector()
        # RESTART-INTEGRITY FIX (audit finding, see CHANGELOG entry): the
        # single authoritative record of which exact columns, in which
        # exact order, self.scaler/self.xgb/self.rf were actually fit on.
        # feat_selector.selected is NOT a safe substitute for this -- it
        # is recomputed independently (its own throttle, every call to
        # update()) and can legitimately select a different column set,
        # including one of the SAME length, between scheduled retrains or
        # after a process restart. RobustScaler.transform() only checks
        # column COUNT, never identity, so feeding it feat_selector's
        # latest pick instead of this would let a same-count-but-
        # different-columns mismatch through silently -- reproduced
        # directly in the audit (two disjoint 23-column sets both
        # produced confident, non-neutral, wrong predictions with no
        # exception). predict() below refuses to run whenever the
        # currently-selected columns don't exactly equal this list.
        self.fitted_features: List[str] = []
        # Observability for the above (Requirement D): checkable without
        # parsing logs. Does not change predict()'s existing return
        # signature, so no call site needs to change.
        self.last_predict_status: str = "untrained"
        # MODEL LIFECYCLE (release mandate #4/#5): exactly one of
        #   "untrained" - no valid trained state exists
        #   "trained"   - fitted in THIS process by train()
        #   "loaded"    - restored from a persisted bundle that passed the
        #                 integrity manifest + consistency checks in load()
        #   "invalid"   - a persisted bundle exists but cannot be trusted
        #                 (missing/corrupted/partially written/inconsistent).
        #                 self.trained is forced False in this state, so an
        #                 invalid model can never be silently used.
        self.model_state: str = "untrained"
        self.invalid_reason: str = ""
        self.model_meta: Dict[str, Any] = {}
        self._cal_probs:  List[float] = []   # OOS probs for calibration fitting
        self._cal_labels: List[int]   = []   # corresponding true labels
        os.makedirs(model_dir, exist_ok=True)
        if not (XGB_OK and SKLEARN_OK):
            log.warning("XGBoost or sklearn missing — ML predictions disabled")

    def _prep(self, df: pd.DataFrame, lookahead: int = 1) -> Tuple[Optional[np.ndarray], Optional[np.ndarray], List[str]]:
        # Use IC-filtered features when available (Phase A)
        if self.feat_selector.selected:
            avail = [c for c in self.feat_selector.selected if c in df.columns]
        else:
            avail = [c for c in FEATURE_COLS if c in df.columns]
        if len(avail) < 10:
            return None, None, avail
        tgt   = (df["close"].shift(-lookahead) > df["close"]).astype(int)
        X     = df[avail].copy()
        y     = tgt
        valid = ~y.isna()
        X, y  = X[valid], y[valid]
        # Anti-leakage: drop the trailing `lookahead` rows, whose forward
        # label is not yet known. NOTE: the comparison above yields False
        # (-> 0) rather than NaN where close.shift(-k) is missing, so those
        # rows carry a SPURIOUS 0 label that the isna() mask does not
        # remove. For lookahead=1 (the only value used anywhere) dropping
        # one row is exactly right and behavior is unchanged; dropping
        # `lookahead` rows keeps this correct if a larger horizon is used.
        n_drop = max(1, int(lookahead))
        return X.values[:-n_drop], y.values[:-n_drop], avail

    def train(self, df: pd.DataFrame, n_splits: int = 5) -> dict:
        if not (XGB_OK and SKLEARN_OK):
            return {"overall_accuracy": 0.0, "overall_precision": 0.0, "fold_accuracies": [],
                    "holdout_accuracy": 0.0, "holdout_precision": 0.0, "holdout_n": 0,
                    "status": "ml_unavailable"}

        # ── STAGE V FIX (found via execution testing, not code review):
        # FeatureSelector.update() previously ran AFTER _prep() had
        # already captured this call's feature set. _prep() reads
        # self.feat_selector.selected to decide which columns to use;
        # if update() changes that list (e.g. first-ever training run,
        # 46 columns -> 28 selected), the scaler/model end up fit on
        # one feature count while the VERY NEXT predict() call's
        # _prep() reads the NOW-updated, different-sized selected list
        # -- a guaranteed "X has N features, but RobustScaler is
        # expecting M features" crash on first predict() after cold
        # start. Reproduced directly in this build: predict() failed
        # immediately after train() with exactly this error before this
        # fix. Fix: run feature selection BEFORE _prep(), so the same
        # selected-feature list is used consistently for training and
        # for every prediction until the next scheduled update().
        #
        # ── Phase A fix (data-acquisition/pre-training remediation pass):
        # FeatureSelector.update() must never see the chronological
        # holdout window -- confirmed via direct adversarial testing that
        # the previous ordering (this call ran on the FULL, unsplit df,
        # here, before the holdout split below) let a feature with zero
        # real predictive power in the training window get selected
        # purely because of spurious correlation confined to the final
        # 15% (the same window later reported as "never touched during
        # training" for holdout_accuracy). Fix: determine the
        # chronological training/holdout boundary FIRST, using the exact
        # same HOLDOUT_FRAC this method passes to
        # time_ordered_holdout_split() a few lines below (one shared
        # constant, so the two can never drift apart), and give
        # FeatureSelector ONLY that pre-holdout slice. _prep() (called
        # next) only ever drops a small, fixed number of rows off the
        # very END of df relative to this boundary (the forward-return
        # NaN row(s) plus one more for its own anti-leakage rule), so
        # this boundary can only be equal to or slightly MORE
        # conservative than the eventual X/y-level split -- it can never
        # let a holdout row leak into what FeatureSelector sees.
        HOLDOUT_FRAC = 0.15
        n_holdout_est   = max(1, int(len(df) * HOLDOUT_FRAC))
        train_boundary  = max(0, len(df) - n_holdout_est)
        if len(df) >= 100:
            # Recompute at EVERY refit: the selection is only allowed to
            # change here, atomically with the scaler/xgb/rf fit that
            # consumes it (see MetaModel.update() for why it must not
            # change between refits).
            self.feat_selector.update(df.iloc[:train_boundary], FEATURE_COLS, force=True)

        # ── DEFECT-2 fix (pretraining integrity gate audit): a single
        # named LOOKAHEAD, matching _prep()'s own default, used for
        # BOTH the label horizon and the embargo below -- so they can
        # never silently drift apart the way two independent literal
        # `1`s could. Without this embargo, the LAST training row's
        # label (tgt[i] = 1[close[i+LOOKAHEAD] > close[i]]) is computed
        # from a close price that belongs to the FIRST holdout row --
        # proven by exact index arithmetic during the audit: since
        # _prep() only truncates from the end of df (no offset), row k
        # of the returned X/y maps to row k of the original df, so
        # y[n_train-1] = 1[close[n_train] > close[n_train-1]], and
        # close[n_train] IS X_hold[0]'s own close. embargo=LOOKAHEAD
        # drops that one row from the training side, closing the gap.
        LOOKAHEAD = 1
        X, y, feats = self._prep(df, lookahead=LOOKAHEAD)
        if X is None or len(X) < 200:
            log.warning("MetaModel: insufficient data for training")
            return {"overall_accuracy": 0.0, "overall_precision": 0.0, "fold_accuracies": [],
                    "holdout_accuracy": 0.0, "holdout_precision": 0.0, "holdout_n": 0,
                    "status": "insufficient_data"}

        # ── STAGE V FIX (Finding #2): genuine held-out evaluation ──────
        # X_train/y_train is everything the model is EVER allowed to see
        # (both for walk-forward CV folds below AND for the final
        # production fit). X_hold/y_hold is the most recent slice of the
        # data and is used for exactly one purpose: scoring the EXACT
        # object that gets deployed, once, after it is fully trained.
        # This is what makes "holdout_accuracy" below a real answer to
        # "how will the deployed model perform on data it has never
        # seen in any form" rather than an average over models that
        # were later discarded and refit on more data.
        try:
            X_train, y_train, X_hold, y_hold = time_ordered_holdout_split(
                X, y, holdout_frac=HOLDOUT_FRAC, embargo=LOOKAHEAD)
        except ValueError as exc:
            log.warning(f"MetaModel: {exc} — proceeding without a held-out "
                        f"split; holdout_accuracy will be reported as null. "
                        f"This should only happen on a very small bootstrap "
                        f"dataset.")
            X_train, y_train, X_hold, y_hold = X, y, None, None

        log.info(f"MetaModel training: {len(X_train)} train / "
                f"{0 if X_hold is None else len(X_hold)} held-out samples, "
                f"{len(feats)} features, {n_splits} folds")

        self.scaler = RobustScaler()
        self.xgb, self.rf = build_primary_estimators()
        # (feature selection now runs before _prep(), at the top of this
        # method -- see the STAGE V FIX comment there. Running it again
        # here would re-introduce the exact ordering bug just fixed.)

        tscv = TimeSeriesSplit(n_splits=n_splits)
        all_preds, all_true, fold_accs, all_oos_probs = [], [], [], []
        for fold, (tr, te) in enumerate(tscv.split(X_train)):
            Xtr, Xte = X_train[tr], X_train[te]
            ytr, yte = y_train[tr], y_train[te]
            Xtr_s = self.scaler.fit_transform(Xtr)
            Xte_s = self.scaler.transform(Xte)
            self.xgb.fit(Xtr_s, ytr)
            self.rf.fit(Xtr_s, ytr)
            p_xgb = self.xgb.predict_proba(Xte_s)[:,1]
            p_rf  = self.rf.predict_proba(Xte_s)[:,1]
            prob  = p_xgb*0.6 + p_rf*0.4
            pred  = (prob > 0.5).astype(int)
            acc   = float(accuracy_score(yte, pred))
            fold_accs.append(acc)
            all_preds.extend(pred.tolist())
            all_true.extend(yte.tolist())
            all_oos_probs.extend(prob.tolist())
            log.info(f"  Fold {fold+1}: acc={acc:.1%}  n={len(yte)}")

        # Final fit — on X_train/y_train ONLY (the holdout is never
        # touched here). This is now, by construction, THE model that
        # gets deployed AND the model whose holdout score is reported.
        Xs = self.scaler.fit_transform(X_train)
        self.xgb.fit(Xs, y_train); self.rf.fit(Xs, y_train)
        self.trained = True
        # RESTART-INTEGRITY FIX: record, atomically with the fit just
        # above, the exact ordered column list self.scaler/xgb/rf were
        # actually fit on. `feats` (from _prep() at the top of this
        # method) IS that list -- X_train's columns are df[feats]. This
        # is the only place this attribute is ever written, so it can
        # never silently diverge from what the models were really fit on.
        self.fitted_features = list(feats)

        oa  = float(accuracy_score(all_true, all_preds)) if all_true else 0.0
        opr = float(precision_score(all_true, all_preds, zero_division=0)) if all_true else 0.0
        self._recent_acc = fold_accs[-3:]

        # ── The number that actually matters: score the deployed
        # object, exactly as constructed above, on data it has never
        # seen in any capacity. ──────────────────────────────────────
        holdout_acc, holdout_prec, holdout_n = None, None, 0
        if X_hold is not None and len(X_hold) > 0:
            Xh_s = self.scaler.transform(X_hold)
            p_xgb_h = self.xgb.predict_proba(Xh_s)[:, 1]
            p_rf_h  = self.rf.predict_proba(Xh_s)[:, 1]
            prob_h  = p_xgb_h * 0.6 + p_rf_h * 0.4
            pred_h  = (prob_h > 0.5).astype(int)
            holdout_acc  = float(accuracy_score(y_hold, pred_h))
            holdout_prec = float(precision_score(y_hold, pred_h, zero_division=0))
            holdout_n    = int(len(y_hold))
            self._recent_holdout_acc.append(holdout_acc)
            self._recent_holdout_acc = self._recent_holdout_acc[-5:]
            log.info(f"MetaModel HOLDOUT (never seen during training, "
                    f"deployed model, deployed scaler): "
                    f"accuracy={holdout_acc:.1%} precision={holdout_prec:.1%} "
                    f"n={holdout_n}")

        # Phase A: calibrate on OOS probabilities from the walk-forward
        # folds only (the holdout stays untouched by calibration too).
        if len(all_oos_probs) >= self.calibrator.MIN_SAMPLES and len(set(all_true)) >= 2:
            cs = self.calibrator.fit(np.array(all_true,dtype=float),
                                     np.array(all_oos_probs,dtype=float))
            log.info(f"Calibrator: {cs}")
            _calibrated = True
        else:
            # Never pair a freshly fitted model with a calibrator left over
            # from a previous training run (calibration-state integrity).
            self.calibrator.calibrator = None
            self.calibrator.trained    = False
            _calibrated = False
        _now = datetime.utcnow()
        self.model_state    = "trained"
        self.invalid_reason = ""
        self.model_meta = {
            "format_version": 1,
            "model_version":  f"metamodel-{_now:%Y%m%dT%H%M%SZ}",
            "trained_at":     _now.isoformat() + "Z",
            "dataset_id":     self._dataset_fingerprint(df),
            "n_train_rows":   int(len(X_train)),
            "n_holdout_rows": int(holdout_n),
            "n_features":     int(len(feats)),
            "lookahead":      int(LOOKAHEAD),
            "holdout_frac":   float(HOLDOUT_FRAC),
            "holdout_accuracy": None if holdout_acc is None else round(float(holdout_acc), 4),
            "calibrated":     bool(_calibrated),
        }
        log.info(f"MetaModel trained | fold_cv_accuracy={oa:.1%} | "
                f"fold_cv_precision={opr:.1%} | "
                f"holdout_accuracy={'n/a' if holdout_acc is None else f'{holdout_acc:.1%}'}")
        return {"overall_accuracy": oa, "overall_precision": opr, "fold_accuracies": fold_accs,
                "holdout_accuracy": holdout_acc, "holdout_precision": holdout_prec,
                "holdout_n": holdout_n, "status": "complete"}

    @staticmethod
    def _dataset_fingerprint(df: pd.DataFrame) -> str:
        """Short reproducible identifier of the exact training frame
        (row count, first/last timestamp, and the close-price bytes)."""
        h = hashlib.sha256()
        try:
            h.update(str(len(df)).encode())
            h.update(str(df.index[0]).encode())
            h.update(str(df.index[-1]).encode())
            h.update(np.ascontiguousarray(df["close"].to_numpy(dtype="float64")).tobytes())
        except Exception:
            h.update(b"unfingerprintable")
        return h.hexdigest()[:16]

    def model_status(self) -> dict:
        """Observable model lifecycle status (no log parsing needed)."""
        m = self.model_meta or {}
        return {"state": self.model_state,
                "last_predict_status": self.last_predict_status,
                "invalid_reason": self.invalid_reason,
                "model_version": m.get("model_version"),
                "trained_at": m.get("trained_at"),
                "dataset_id": m.get("dataset_id"),
                "n_features": len(self.fitted_features),
                "calibrated": m.get("calibrated"),
                "holdout_accuracy": m.get("holdout_accuracy")}

    def predict(self, df: pd.DataFrame) -> Tuple[int, float, float]:
        if not self.trained or self.scaler is None or not self.fitted_features:
            self.last_predict_status = ("invalid" if self.model_state == "invalid"
                                        else "untrained")
            return 0, 0.5, 0.0
        X, _, feats = self._prep(df)
        if X is None or len(X) == 0:
            self.last_predict_status = "untrained"
            return 0, 0.5, 0.0
        # RESTART-INTEGRITY FIX: feats is whatever feat_selector.selected
        # currently says (recomputed on its own schedule, independent of
        # when self.scaler/xgb/rf were last actually fit). Only proceed
        # if it EXACTLY matches (identity + order) fitted_features -- the
        # columns the loaded/fitted scaler and models were really fit on.
        # A count-only check is not enough: same-length-different-columns
        # was empirically shown to pass RobustScaler.transform() silently
        # and produce a confident, non-neutral, wrong prediction. Refuse
        # and fail safe instead, every call, not just after a restart.
        if feats != self.fitted_features:
            self.last_predict_status = "feature_mismatch"
            log.error(f"MetaModel.predict(): refusing to predict -- current "
                      f"feature selection ({len(feats)} col) does not match "
                      f"the {len(self.fitted_features)} column(s) the fitted "
                      f"scaler/models actually expect. This is expected "
                      f"transiently after a restart or a feature reselection; "
                      f"it resolves at the next full retrain. Returning "
                      f"neutral rather than risk a silently wrong signal.")
            return 0, 0.5, 0.0
        # DATA-FLOW FIX (release mandate #3): score the LATEST closed
        # candle. _prep() drops the final row because its TRAINING label
        # is unknown (correct for fitting) -- but predict() previously took
        # X[-1:] from that truncated array, i.e. the SECOND-TO-LAST candle,
        # one candle staler than the SMC/regime/ensemble inputs of the
        # same decision (EnsemblePredictionEngine.predict already uses the
        # true last row). Take the last row of the frame directly.
        X_last = df[feats].iloc[-1:].to_numpy(dtype="float64")
        if not np.isfinite(X_last).all():
            self.last_predict_status = "input_invalid"
            log.warning("MetaModel.predict(): NaN/inf in the latest feature row; "
                        "returning neutral instead of guessing.")
            return 0, 0.5, 0.0
        try:
            Xs    = self.scaler.transform(X_last)
            p_xgb = self.xgb.predict_proba(Xs)[0, 1]
            p_rf  = self.rf.predict_proba(Xs)[0, 1]
            raw   = float(p_xgb * 0.6 + p_rf * 0.4)
            # Phase A: apply probability calibration
            prob  = self.calibrator.calibrate(raw)
            conf  = abs(prob - 0.5) * 200
            dir_  = 1 if prob > 0.55 else (-1 if prob < 0.45 else 0)
            self.last_predict_status = "ok"
            return dir_, round(prob, 4), round(conf, 1)
        except Exception as exc:
            self.last_predict_status = "error"
            log.warning(f"Predict error: {exc}")
            return 0, 0.5, 0.0

    def update(self, df: pd.DataFrame, retrain_every: int = 24):
        self._call_count += 1
        # Phase A fix (data-acquisition/pre-training remediation pass):
        # same leak, second site. This call doesn't do its own holdout
        # split, but its df overlaps with what later becomes
        # df.tail(600)'s holdout window inside the nested self.train()
        # call below (every retrain_every calls) -- so this needs the
        # identical conservative pre-holdout-slice treatment as train()
        # itself, using the same fraction, to avoid leaking that window
        # into feature selection here too. Cadence/architecture
        # unchanged: feature IC still refreshes on every update() call
        # (throttled internally by FeatureSelector's own counter), just
        # never using the trailing 15% to decide it.
        HOLDOUT_FRAC = 0.15
        n_holdout_est  = max(1, int(len(df) * HOLDOUT_FRAC))
        train_boundary = max(0, len(df) - n_holdout_est)
        if len(df) >= 100:
            # SELECTION-DRIFT FIX: once a model is trained, its feature set
            # is frozen until the next refit. Re-running selection here on
            # its own clock (every ~48 cycles) changed .selected while the
            # scaler/xgb/rf stayed fit on the old columns, so predict()
            # correctly refused to run and the AI vote went neutral for up
            # to a full retrain interval -- observed in 2 of 60 real
            # production-path cycles with no restart involved. train() now
            # recomputes the selection itself on every refit, atomically.
            if not self.trained:
                self.feat_selector.update(df.iloc[:train_boundary], FEATURE_COLS)
        if self._call_count < retrain_every:
            return
        self._call_count = 0
        if len(df) >= 200:
            log.info("Adaptive retraining on recent data...")
            stats = self.train(df.tail(600), n_splits=3)
            self.save()
            if self._recent_acc and stats["overall_accuracy"] < (
                    sum(self._recent_acc) / len(self._recent_acc)) - 0.08:
                log.warning("Model drift detected (fold CV accuracy dropped >8%)")
            # STAGE V: fold CV accuracy compares fold-fitted models against
            # each other, which is internally consistent but is not the
            # deployed model. This second check compares the metric that
            # actually describes deployed-model performance on genuinely
            # unseen data across successive retrains.
            if (len(self._recent_holdout_acc) > 1 and
                    stats.get("holdout_accuracy") is not None and
                    stats["holdout_accuracy"] < (
                        sum(self._recent_holdout_acc[:-1]) /
                        len(self._recent_holdout_acc[:-1])) - 0.08):
                log.warning("Model drift detected (HELD-OUT accuracy dropped "
                           ">8% vs recent retrains — this is the metric that "
                           "describes the deployed model, weight this warning "
                           "more heavily than the fold CV one above)")

    _ARTIFACTS = ("xgb.pkl", "rf.pkl", "scaler.pkl", "fitted_features.pkl")
    _MANIFEST  = "model_meta.json"

    def save(self) -> bool:
        """Persist the model bundle. Every artifact is written to a temp
        file and atomically renamed; the integrity manifest (SHA-256 of
        every artifact + the calibrator + provenance metadata) is written
        LAST, so a crash at any point leaves either the previous complete
        bundle or a bundle whose manifest no longer matches -- which
        load() detects and rejects as INVALID rather than trusting."""
        if not (self.trained and JOBLIB_OK):
            return False
        if self.model_state == "invalid":
            log.error("MetaModel.save(): refusing to persist a model in the "
                      "'invalid' state.")
            return False
        try:
            d = self.model_dir
            os.makedirs(d, exist_ok=True)
            objs = {"xgb.pkl": self.xgb, "rf.pkl": self.rf,
                    "scaler.pkl": self.scaler,
                    "fitted_features.pkl": list(self.fitted_features)}
            hashes = {}
            for name in self._ARTIFACTS:
                final = os.path.join(d, name)
                tmp   = final + ".tmp"
                joblib.dump(objs[name], tmp)
                os.replace(tmp, final)
                hashes[name] = _sha256_file(final)
            manifest = dict(self.model_meta)
            manifest["artifacts"] = hashes
            manifest["calibrator_sha256"] = (
                _sha256_file(self.calibrator._path) if self.calibrator.trained else None)
            manifest["saved_at"] = datetime.utcnow().isoformat() + "Z"
            mpath = os.path.join(d, self._MANIFEST)
            with open(mpath + ".tmp", "w") as f:
                json.dump(manifest, f, indent=2, default=str)
            os.replace(mpath + ".tmp", mpath)
            log.info("Models saved")
            return True
        except Exception as exc:
            log.warning(f"Model save failed: {exc}")
            return False

    def _mark_invalid(self, reason: str, severity: str = "error"):
        self.trained        = False
        self.model_state    = "invalid"
        self.invalid_reason = reason
        getattr(log, severity)(
            f"MetaModel.load(): persisted model REJECTED as INVALID -- {reason}. "
            f"It will not be used; a fresh model will be trained.")

    def load(self):
        """Restore a persisted bundle ONLY if it is provably intact and
        self-consistent. States after this call: 'loaded' (verified),
        'untrained' (nothing persisted) or 'invalid' (persisted but not
        trustworthy). Nothing is adopted unless every check passes."""
        if not JOBLIB_OK:
            return
        d = self.model_dir
        paths = {n: os.path.join(d, n) for n in self._ARTIFACTS}
        mpath = os.path.join(d, self._MANIFEST)
        present = [p for p in list(paths.values()) + [mpath] if os.path.exists(p)]
        if not present:
            log.info("No saved models — will train on first run")
            return
        if not os.path.exists(mpath):
            return self._mark_invalid(
                "integrity manifest model_meta.json is missing (legacy or "
                "partially written bundle)", severity="warning")
        try:
            with open(mpath) as f:
                manifest = json.load(f)
        except Exception as exc:
            return self._mark_invalid(f"model_meta.json unreadable ({exc})")
        arts = manifest.get("artifacts") or {}
        for name, p in paths.items():
            if not os.path.exists(p):
                return self._mark_invalid(f"{name} is missing")
            if _sha256_file(p) != arts.get(name):
                return self._mark_invalid(
                    f"{name} does not match the integrity manifest "
                    f"(corrupted, tampered, or partially written save)")
        cal_expected = manifest.get("calibrator_sha256")
        if cal_expected is not None:
            if _sha256_file(self.calibrator._path) != cal_expected:
                return self._mark_invalid(
                    "calibrator state does not belong to this model bundle")
            if not self.calibrator.trained:
                return self._mark_invalid("calibrator file failed to load")
        try:
            xgb_    = joblib.load(paths["xgb.pkl"])
            rf_     = joblib.load(paths["rf.pkl"])
            scaler_ = joblib.load(paths["scaler.pkl"])
            feats_  = joblib.load(paths["fitted_features.pkl"])
        except Exception as exc:
            return self._mark_invalid(f"artifact failed to deserialize ({type(exc).__name__}: {exc})")
        n_expected = getattr(scaler_, "n_features_in_", None)
        if (not isinstance(feats_, list) or not feats_ or
                (n_expected is not None and len(feats_) != n_expected) or
                manifest.get("n_features") not in (None, len(feats_))):
            return self._mark_invalid(
                f"fitted_features is empty/inconsistent with the scaler "
                f"(n_features_in_={n_expected}, manifest n_features="
                f"{manifest.get('n_features')}, got {len(feats_) if isinstance(feats_, list) else feats_!r})")
        # Everything verified -- adopt atomically.
        self.xgb, self.rf, self.scaler = xgb_, rf_, scaler_
        self.fitted_features = feats_
        # Best-effort convenience: resync the selector's candidate list so
        # the next predict() can succeed immediately. NOT the safety
        # mechanism (predict()'s fitted_features check is).
        self.feat_selector.selected = list(feats_)
        if cal_expected is None:
            self.calibrator.calibrator = None
            self.calibrator.trained    = False
        keys = ("format_version", "model_version", "trained_at", "dataset_id",
                "n_train_rows", "n_holdout_rows", "n_features", "lookahead",
                "holdout_frac", "holdout_accuracy", "calibrated")
        self.model_meta     = {k: manifest.get(k) for k in keys}
        self.model_state    = "loaded"
        self.invalid_reason = ""
        self.trained        = True
        log.info(f"Models loaded from disk and verified "
                 f"({len(feats_)} fitted features, version "
                 f"{self.model_meta.get('model_version')})")



# ═══════════════════════════════════════════════════════════════════════
# §11  CONSENSUS GATE — multi-tier confidence, hard 65 floor, dynamic weights
# ═══════════════════════════════════════════════════════════════════════
class ConsensusGate:
    def __init__(self, smc_w=0.40, ai_w=0.35, mom_w=0.25,
                 min_conf=65.0, strong_conf=80.0):
        self.smc_w     = smc_w
        self.ai_w      = ai_w
        self.mom_w     = mom_w
        self.min_conf  = min_conf
        self.strong    = strong_conf
        self._lockdown       = False
        self._consec_losses  = 0
        self._total_trades   = 0
        self._wins           = 0
        self._trade_log: List[dict] = []

    def _momentum_score(self, row: dict) -> float:
        score = 50.0
        rsi   = float(row.get("rsi", 50))
        if rsi < 30:    score += 25
        elif rsi < 40:  score += 12
        elif rsi > 70:  score -= 25
        elif rsi > 60:  score -= 12
        if row.get("macd_bull_cross"): score += 15
        if row.get("macd_bear_cross"): score -= 15
        if row.get("ema_bullish"):     score += 10
        if row.get("ema_bearish"):     score -= 10
        if row.get("vol_spike"):       score += 8
        return float(np.clip(score, 0, 100))

    def evaluate(self, df: pd.DataFrame,
                 ai_dir: int, ai_prob: float, ai_conf: float,
                 dyn_weights: Optional[dict] = None,
                 mtf_result: Optional[dict]  = None,
                 intel: Optional[dict]       = None,
                 hmm_result: Optional[dict]  = None,
                 meta_result: Optional[dict] = None) -> dict:
        # Phase A: meta-labeler hard gate (runs before any scoring)
        if (meta_result and meta_result.get("active")
                and not meta_result.get("approved")):
            return self._hold(
                f"Meta-labeler: {meta_result.get('reason','rejected')}")
        if self._lockdown:
            return self._locked_result()
        row    = df.iloc[-1].to_dict()
        regime = str(row.get("regime","unknown"))
        if regime == "caution":
            return self._hold("caution regime — no trades")

        sw = (dyn_weights or {}).get("smc",      self.smc_w)
        aw = (dyn_weights or {}).get("ai",        self.ai_w)
        mw = (dyn_weights or {}).get("momentum",  self.mom_w)

        smc_bull = float(row.get("smc_bull_score", 0))
        smc_bear = float(row.get("smc_bear_score", 0))
        smc_dir  = 1 if smc_bull > smc_bear else (-1 if smc_bear > smc_bull else 0)
        smc_raw  = smc_bull if smc_dir == 1 else smc_bear

        mom_score = self._momentum_score(row)
        if ai_dir == -1: mom_score = 100 - mom_score

        ai_score = float(ai_conf)

        # Direction vote
        votes = [smc_dir, ai_dir]
        if mtf_result and mtf_result.get("direction"):
            votes.append(mtf_result["direction"])
        bulls = votes.count(1); bears = votes.count(-1)
        final_dir = 1 if bulls > bears else (-1 if bears > bulls else (ai_dir if ai_dir!=0 else 0))
        if final_dir == 0:
            return self._hold("no directional consensus")
        if smc_dir != final_dir:
            smc_raw *= 0.3

        composite = float(smc_raw*sw + ai_score*aw + mom_score*mw)

        # Regime adjustment
        composite += {"trend":5,"volatile":3,"range":-10}.get(regime,0)

        # Phase A: HMM regime intelligence
        if hmm_result and hmm_result.get("hmm_available"):
            hc  = float(hmm_result.get("hmm_confidence",    50))
            htr = float(hmm_result.get("hmm_transition_risk",30))
            hn  = str(hmm_result.get("hmm_regime","unknown"))
            if hc > 70 and hn in ("trend","volatile"):
                composite = min(composite + 4.0, 100)
            if htr > 65:   composite = max(composite - 10.0, 0)
            elif htr > 45: composite = max(composite - 5.0,  0)
            if hn not in ("unknown", regime):
                composite = max(composite - 3.0, 0)

        # MTF confluence bonus/penalty
        if mtf_result:
            cs = float(mtf_result.get("confluence_score",50))
            composite += (cs - 50) * 0.15
            if mtf_result.get("agreement",1) < 0.5:
                composite -= 10

        # Intel adjustment
        if intel:
            fs = float(intel.get("funding_signal",0))
            es = float(intel.get("exhaustion_signal",0))
            if fs == final_dir:  composite += 5
            if fs == -final_dir: composite -= 8
            if es == -final_dir: composite -= 10

        composite = float(np.clip(composite, 0, 100))
        if composite >= self.strong:
            signal, strength = ("BUY" if final_dir==1 else "SELL"), "STRONG"
        elif composite >= self.min_conf:
            signal, strength = ("BUY" if final_dir==1 else "SELL"), "VALID"
        else:
            return self._hold(f"confidence {composite:.1f} below {self.min_conf}")

        return {
            "signal":              signal,
            "confidence":          round(composite, 1),
            "strength":            strength,
            "direction":           final_dir,
            "smc_score":           round(smc_raw, 1),
            "momentum_score":      round(mom_score, 1),
            "ai_score":            round(ai_score, 1),
            "regime":              regime,
            "hmm_regime":          (hmm_result or {}).get("hmm_regime",          regime),
            "hmm_confidence":      (hmm_result or {}).get("hmm_confidence",        50.0),
            "hmm_transition_risk": (hmm_result or {}).get("hmm_transition_risk",   30.0),
            "hmm_available":       (hmm_result or {}).get("hmm_available",         False),
        }

    def record_outcome(self, won: bool):
        self._total_trades += 1
        if won:
            self._wins += 1; self._consec_losses = 0
        else:
            self._consec_losses += 1
            if self._consec_losses >= 3:
                self._lockdown = True
                log.warning("Consensus gate: LOCKDOWN activated after 3 consecutive losses")

    def reset_lockdown(self):
        self._lockdown = False; self._consec_losses = 0
        log.info("Lockdown reset")

    @property
    def win_rate(self) -> float:
        return self._wins / max(self._total_trades, 1)

    def _hold(self, reason: str) -> dict:
        return {"signal":"HOLD","confidence":0,"strength":"NONE",
                "direction":0,"smc_score":0,"momentum_score":0,
                "ai_score":0,"regime":"unknown","reason":reason}

    def _locked_result(self) -> dict:
        return {"signal":"LOCKED","confidence":0,"strength":"NONE",
                "direction":0,"smc_score":0,"momentum_score":0,
                "ai_score":0,"regime":"LOCKED",
                "reason":"lockdown after 3 consecutive losses"}


# ═══════════════════════════════════════════════════════════════════════
# §12  ADAPTIVE BRAIN — experience replay, recalibration, anti-overfitting
# ═══════════════════════════════════════════════════════════════════════
class ExperienceMemory:
    """Stores trade fingerprints + outcomes. Persists to disk."""
    MIN_SAMPLE = 5
    SIMILARITY = 0.70

    def __init__(self, max_size: int = 500):
        self.memories  = deque(maxlen=max_size)
        self._path     = state_path("brain_data/experience.json")
        os.makedirs(os.path.dirname(os.path.abspath(self._path)) or "brain_data", exist_ok=True)
        self._load()

    def _fp(self, row: dict) -> dict:
        rsi = float(row.get("rsi", 50))
        return {
            "regime":    str(row.get("regime","?")),
            "rsi_zone":  "low" if rsi<35 else "high" if rsi>65 else "mid",
            "ema_align": "bull" if row.get("ema_bullish") else "bear" if row.get("ema_bearish") else "mixed",
            "vol_spike": bool(row.get("vol_spike")),
            "smc_dir":   int(np.sign(row.get("smc_net_score",0))),
            "bos":       bool(row.get("bos_bull") or row.get("bos_bear")),
            "session":   "ldn" if row.get("session_london") else "ny" if row.get("session_ny") else "asia",
            "vol_state": "exp" if row.get("vol_expanding") else "comp" if row.get("vol_compressing") else "norm",
        }

    def _sim(self, a: dict, b: dict) -> float:
        keys = a.keys(); return sum(a[k]==b.get(k) for k in keys)/len(keys)

    def store(self, row: dict, signal: str, won: bool, pnl_pct: float = 0.0):
        self.memories.append({
            "fp": self._fp(row), "signal": signal,
            "won": int(won), "pnl": float(pnl_pct),
            "ts": datetime.utcnow().isoformat(),
        })
        self._save()

    def recall(self, row: dict) -> Tuple[Optional[float], int]:
        if len(self.memories) < self.MIN_SAMPLE:
            return None, 0
        fp  = self._fp(row)
        sim = [m for m in self.memories if self._sim(fp, m["fp"]) >= self.SIMILARITY]
        if len(sim) < self.MIN_SAMPLE:
            return None, len(sim)
        wr = sum(m["won"] for m in sim) / len(sim)
        return round(wr, 3), len(sim)

    def prune_old(self, max_age_days: int = 90):
        cutoff = datetime.utcnow() - timedelta(days=max_age_days)
        pruned = [m for m in self.memories
                  if datetime.fromisoformat(m["ts"]) > cutoff]
        self.memories = deque(pruned, maxlen=500)
        self._save()

    def _save(self):
        try:
            with open(self._path,"w") as f:
                json.dump(list(self.memories), f, default=str)
        except OSError: pass

    def _load(self):
        try:
            if os.path.exists(self._path):
                with open(self._path,"r") as f:
                    data = json.load(f)
                self.memories = deque(data, maxlen=500)
        except Exception as _load_exc:
            log.debug(f"ExperienceMemory: failed to load persisted state ({_load_exc}); continuing with defaults")


class PerformanceTracker:
    def __init__(self, window: int = 200):
        self.records: deque = deque(maxlen=window)

    def record(self, regime: str, session: str,
               smc_right: bool, ai_right: bool, mom_right: bool, won: bool):
        self.records.append({
            "regime":smc_right,"session":session,
            "smc":int(smc_right),"ai":int(ai_right),"mom":int(mom_right),
            "won":int(won),
        })

    def engine_accuracy(self, regime: str = None, last_n: int = 40) -> dict:
        recs = list(self.records)
        if regime:
            recs = [r for r in recs if r.get("regime")==regime]
        recs = recs[-last_n:]
        if len(recs) < 5:
            return {"smc":0.5,"ai":0.5,"momentum":0.5}
        return {
            "smc":      round(np.mean([r["smc"] for r in recs]),3),
            "ai":       round(np.mean([r["ai"]  for r in recs]),3),
            "momentum": round(np.mean([r["mom"] for r in recs]),3),
        }

    def overall_wr(self, last_n: int = 50) -> float:
        recs = list(self.records)[-last_n:]
        return round(np.mean([r["won"] for r in recs])*100,1) if recs else 0.0

    def by_condition(self) -> dict:
        recs = list(self.records)
        if not recs: return {}
        df = pd.DataFrame(recs)
        out = {}
        for col in ["regime","session"]:
            if col in df.columns:
                for val in df[col].unique():
                    sub = df[df[col]==val]
                    if len(sub) >= 3:
                        out[f"{col}:{val}"] = f"{sub['won'].mean()*100:.1f}%"
        return out


class DynamicWeightManager:
    BASE  = {"smc":0.40,"ai":0.35,"momentum":0.25}
    MIN_W = 0.15; MAX_W = 0.60; BLEND = 0.30
    MIN_SAMPLES = 15    # anti-overfitting: don't shift weights on small samples

    def __init__(self, tracker: PerformanceTracker):
        self.tracker = tracker
        self.current = self.BASE.copy()

    def compute(self, regime: str = None) -> dict:
        acc   = self.tracker.engine_accuracy(regime=regime)
        recs  = list(self.tracker.records)
        # Sample-size protection: if too few records, return base weights
        if len(recs) < self.MIN_SAMPLES:
            return self.BASE.copy()
        total = sum(acc.values()) or 1.0
        raw   = {k: v/total for k,v in acc.items()}
        blended = {k:(1-self.BLEND)*self.BASE[k]+self.BLEND*raw.get(k,self.BASE[k])
                   for k in self.BASE}
        clamped = {k:max(self.MIN_W,min(self.MAX_W,v)) for k,v in blended.items()}
        tw = sum(clamped.values())
        self.current = {k:round(v/tw,3) for k,v in clamped.items()}
        return self.current


class SetupGrader:
    def grade(self, eval_r: dict, transition_risk: float,
              hist_wr: Optional[float], intel: Optional[dict] = None) -> dict:
        score, factors = 0, []
        conf   = float(eval_r.get("confidence", 0))
        regime = str(eval_r.get("regime","unknown"))
        smc    = float(eval_r.get("smc_score",0))
        ai     = float(eval_r.get("ai_score",0))
        mom    = float(eval_r.get("momentum_score",0))

        if conf >= 85:   score+=30; factors.append("Conf≥85")
        elif conf >= 75: score+=20; factors.append("Conf≥75")
        elif conf >= 65: score+=10; factors.append("Conf≥65")

        if regime=="trend":    score+=20; factors.append("+trend")
        elif regime=="volatile":score+=12; factors.append("+volatile")
        elif regime=="range":  score+=4;  factors.append("+range")
        else:                  score-=10; factors.append("-caution")

        strong = sum([smc>65, ai>65, mom>65])
        if strong==3:   score+=25; factors.append("3-engine agree")
        elif strong==2: score+=15; factors.append("2-engine agree")
        elif strong==1: score+=5

        if transition_risk > 60:   score-=30; factors.append(f"-transition{transition_risk:.0f}")
        elif transition_risk > 40: score-=15

        if hist_wr is not None:
            if hist_wr >= 0.70:   score+=20; factors.append(f"+mem{hist_wr:.0%}")
            elif hist_wr >= 0.58: score+=10
            elif hist_wr < 0.40:  score-=20; factors.append(f"-mem{hist_wr:.0%}")

        if intel:
            if intel.get("vol_regime") == "explosive": score -= 10
            if abs(intel.get("funding_signal",0)) > 0: score += 5

        score = int(np.clip(score, 0, 100))
        grade, tradeable = (
            ("A+",True) if score>=80 else
            ("A", True) if score>=65 else
            ("B", False) if score>=45 else
            ("C", False)
        )
        return {"grade":grade,"score":score,"tradeable":tradeable,"factors":factors}


class MarketPsychology:
    def compute(self, df: pd.DataFrame) -> dict:
        if len(df) < 15:
            return {"score":50,"state":"neutral","caution_long":False,"caution_short":False}
        row   = df.iloc[-1]
        vals  = [float(row.get("rsi",50))]
        rp    = float(row.get("range_position",0.5) or 0.5)
        vals.append(rp*100)
        if "is_bullish" in df.columns:
            vals.append(float(df["is_bullish"].iloc[-10:].mean())*100)
        vals.append(float(row.get("buy_pressure",0.5) or 0.5)*100)
        dh = float(row.get("dist_from_high",0.05) or 0.05)
        vals.append(max(0.0, 100.0 - dh*800))
        fg = float(np.clip(np.mean(vals),0,100))
        if fg<=20:    state="extreme_fear"
        elif fg<=38:  state="fear"
        elif fg<=62:  state="neutral"
        elif fg<=80:  state="greed"
        else:         state="extreme_greed"
        return {
            "score":fg, "state":state,
            "caution_long":  state=="extreme_greed",
            "caution_short": state=="extreme_fear",
        }


class AdaptiveBrain:
    """Master expert intelligence layer combining all adaptive components."""
    def __init__(self):
        self.memory   = ExperienceMemory()
        self.tracker  = PerformanceTracker()
        self.weights  = DynamicWeightManager(self.tracker)
        self.grader   = SetupGrader()
        self.psych    = MarketPsychology()
        self._data_quality_frozen = False
        log.info(f"AdaptiveBrain loaded ({len(self.memory.memories)} memories)")

    def get_weights(self, regime: str = None) -> dict:
        return self.weights.compute(regime)

    def analyze(self, df: pd.DataFrame, eval_r: dict,
                intel: Optional[dict] = None) -> dict:
        row       = df.iloc[-1].to_dict()
        direction = int(eval_r.get("direction", 0))
        orig_sig  = eval_r.get("signal","HOLD")
        confidence= float(eval_r.get("confidence",0))

        t_risk  = float(df.iloc[-1].get("transition_risk",0))
        psych   = self.psych.compute(df)
        hist_wr, n_mem = self.memory.recall(row)
        grade_r = self.grader.grade(eval_r, t_risk, hist_wr, intel)

        # ── Override logic ──────────────────────────────────────────
        final   = orig_sig
        override= None

        if self._data_quality_frozen and orig_sig in ("BUY","SELL"):
            final    = "HOLD"; override="Learning frozen: weak data quality"
        elif t_risk >= 65 and orig_sig in ("BUY","SELL"):
            final    = "HOLD"; override=f"Regime transition risk {t_risk:.0f}%"
        elif not grade_r["tradeable"] and orig_sig in ("BUY","SELL"):
            final    = "HOLD"; override=f"Grade {grade_r['grade']} not tradeable"
        elif psych["caution_long"] and direction==1:
            final    = "HOLD"; override="Extreme greed — caution on longs"
        elif psych["caution_short"] and direction==-1:
            final    = "HOLD"; override="Extreme fear — caution on shorts"
        elif hist_wr is not None and hist_wr < 0.38 and n_mem >= 8:
            final    = "HOLD"; override=f"Memory: {hist_wr:.0%} win rate on {n_mem} similar setups"

        # Confidence boost when all expert layers align
        if (final in ("BUY","SELL") and grade_r["grade"] in ("A+","A") and
                t_risk < 25 and (hist_wr is None or hist_wr > 0.60)):
            confidence = round(min(confidence * 1.08, 100), 1)

        return {
            "final_signal":    final,
            "original_signal": orig_sig,
            "override_reason": override,
            "confidence":      confidence,
            "direction":       direction,
            "trade_approved":  final in ("BUY","SELL"),
            "grade":           grade_r["grade"],
            "grade_score":     grade_r["score"],
            "grade_factors":   grade_r["factors"],
            "transition_risk": t_risk,
            "fear_greed":      psych["score"],
            "market_state":    psych["state"],
            "hist_win_rate":   hist_wr,
            "memory_count":    n_mem,
            "weights":         {k:f"{v:.1%}" for k,v in self.weights.current.items()},
        }

    def learn(self, row: dict, signal: str, won: bool, pnl_pct: float,
              smc_right: bool, ai_right: bool, mom_right: bool, session: str):
        self.memory.store(row, signal, won, pnl_pct)
        regime = str(row.get("regime","unknown"))
        self.tracker.record(regime, session, smc_right, ai_right, mom_right, won)

    def freeze_learning(self, reason: str = ""):
        self._data_quality_frozen = True
        log.warning(f"Learning frozen: {reason}")

    def unfreeze_learning(self):
        self._data_quality_frozen = False


# ═══════════════════════════════════════════════════════════════════════
# §13  RISK MANAGER — institutional-grade capital protection
# ═══════════════════════════════════════════════════════════════════════
@dataclass
class RiskReport:
    trade_allowed:     bool  = False
    risk_score:        float = 100.0
    protection_reason: str   = ""
    position_size_usd:   float = 0.0
    position_size_units: float = 0.0
    position_size_pct:   float = 0.0
    equity_at_risk_usd:  float = 0.0
    equity_at_risk_pct:  float = 0.0
    sizing_method:       str   = ""
    entry_price:         float = 0.0
    stop_price:          float = 0.0
    target_price:        float = 0.0
    stop_distance_pct:   float = 0.0
    target_distance_pct: float = 0.0
    risk_reward_ratio:   float = 0.0
    account_state:       str   = "normal"
    circuit_breaker:     bool  = False
    recovery_mode:       bool  = False
    consecutive_losses:  int   = 0
    daily_pnl_pct:       float = 0.0
    daily_limit_pct:     float = 3.0
    daily_remaining_pct: float = 3.0
    weekly_pnl_pct:      float = 0.0
    drawdown_pct:        float = 0.0
    checks_passed: List[str]   = field(default_factory=list)
    checks_failed: List[str]   = field(default_factory=list)
    timestamp: str             = field(default_factory=lambda: datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC"))


# ═══════════════════════════════════════════════════════════════════════
# §7.0 CENTRAL NUMERIC VALIDATION (QX-02, QX-15)
# ═══════════════════════════════════════════════════════════════════════
def is_valid_finite_number(val: Any, positive_only: bool = False, strictly_positive: bool = False) -> bool:
    """Central numeric validation utility.
    Rejects: NaN, +inf, -inf, non-numeric types, strings, None, and booleans.
    """
    if val is None or isinstance(val, bool):
        return False
    if not isinstance(val, (int, float)):
        return False
    if not math.isfinite(val):
        return False
    if strictly_positive and val <= 0:
        return False
    if positive_only and val < 0:
        return False
    return True


def atomic_write_json(path: str, data: Any, indent: Optional[int] = None, allow_nan: bool = False) -> None:
    """Atomic JSON persistence with fsync and strict NaN/Inf rejection (QX-08)."""
    abs_path = os.path.abspath(path)
    target_dir = os.path.dirname(abs_path) or "."
    os.makedirs(target_dir, exist_ok=True)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target_dir, delete=False) as tf:
            tmp_path = tf.name
            json.dump(data, tf, indent=indent, allow_nan=allow_nan, default=str)
            tf.flush()
            os.fsync(tf.fileno())
        os.replace(tmp_path, abs_path)
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        raise


_STATE_DIR_LOCAL = threading.local()


@contextmanager
def use_state_dir(path: str):
    """Thread-local state directory binding for isolated per-symbol paths (QX-16)."""
    prev = getattr(_STATE_DIR_LOCAL, "path", None)
    _STATE_DIR_LOCAL.path = os.path.abspath(path)
    try:
        yield _STATE_DIR_LOCAL.path
    finally:
        _STATE_DIR_LOCAL.path = prev


def state_path(rel: str) -> str:
    """Resolve relative state path against thread-local state dir if active (QX-16)."""
    base = getattr(_STATE_DIR_LOCAL, "path", None)
    if base and rel and not os.path.isabs(rel):
        return os.path.join(base, rel)
    return rel


def append_jsonl_bounded(path: str, record: Any, max_bytes: int = 10_000_000, backups: int = 3) -> None:
    """Append JSON line with size-based log rotation to bound disk growth (QX-22)."""
    abs_path = os.path.abspath(path)
    parent = os.path.dirname(abs_path) or "."
    os.makedirs(parent, exist_ok=True)
    if os.path.exists(abs_path):
        try:
            if os.path.getsize(abs_path) >= max_bytes:
                for i in range(backups, 0, -1):
                    src = abs_path if i == 1 else f"{abs_path}.{i-1}"
                    dst = f"{abs_path}.{i}"
                    if os.path.exists(src):
                        os.replace(src, dst)
        except OSError:
            pass
    with open(abs_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, default=str) + "\n")


class AccountState:
    NORMAL="normal"; CAUTION="caution"; RECOVERY="recovery"; LOCKED="locked"

    def __init__(self, initial_equity: float = 10_000.0):
        self._path          = state_path("brain_data/account_state.json")
        if not is_valid_finite_number(initial_equity, strictly_positive=True):
            initial_equity = 10_000.0
        self.initial_equity = float(initial_equity)
        self.current_equity = float(initial_equity)
        self.peak_equity    = float(initial_equity)
        self.day_start      = float(initial_equity)
        self.week_start     = float(initial_equity)
        self.consec_losses  = 0
        self.consec_wins    = 0
        self.recovery_left  = 0
        self.total_trades   = 0
        self.total_wins     = 0
        self.total_losses   = 0
        self._last_day      = datetime.utcnow().date()
        self._last_week     = datetime.utcnow().isocalendar()[1]
        os.makedirs(os.path.dirname(os.path.abspath(self._path)) or "brain_data", exist_ok=True)
        self._load()

    def check_resets(self):
        now = datetime.utcnow()
        if now.date() != self._last_day:
            self.day_start = self.current_equity
            self._last_day = now.date()
        if now.isocalendar()[1] != self._last_week:
            self.week_start     = self.current_equity
            self._last_week     = now.isocalendar()[1]

    def update(self, pnl_usd: float, won: bool):
        self.check_resets()
        if not is_valid_finite_number(pnl_usd):
            log.critical(f"AccountState: rejected non-finite P&L ({pnl_usd}). Equity preserved, activating PAPER_HALT.")
            PAPER_HALT.activate(f"INVALID_FINANCIAL_NUMERIC: non-finite pnl_usd {pnl_usd}")
            return
        target_equity = self.current_equity + pnl_usd
        if not is_valid_finite_number(target_equity, strictly_positive=True):
            log.critical(f"AccountState: resulting equity ({target_equity}) non-positive or non-finite. Equity preserved, activating PAPER_HALT.")
            PAPER_HALT.activate(f"INVALID_FINANCIAL_NUMERIC: non-positive equity {target_equity}")
            return

        self.current_equity = target_equity
        self.total_trades   += 1
        if won:
            self.total_wins += 1; self.consec_wins += 1; self.consec_losses = 0
            if self.recovery_left > 0: self.recovery_left -= 1
        else:
            self.total_losses += 1; self.consec_losses += 1; self.consec_wins = 0
            if self.consec_losses >= 3 and self.recovery_left == 0:
                self.recovery_left = 5
        if self.current_equity > self.peak_equity:
            self.peak_equity = self.current_equity
        self._save()

    @property
    def daily_pnl(self)  -> float:
        if not is_valid_finite_number(self.current_equity, strictly_positive=True) or not is_valid_finite_number(self.day_start, strictly_positive=True):
            return 0.0
        return (self.current_equity - self.day_start) / self.day_start * 100

    @property
    def weekly_pnl(self) -> float:
        if not is_valid_finite_number(self.current_equity, strictly_positive=True) or not is_valid_finite_number(self.week_start, strictly_positive=True):
            return 0.0
        return (self.current_equity - self.week_start) / self.week_start * 100

    @property
    def peak_dd(self)    -> float:
        if not is_valid_finite_number(self.current_equity, strictly_positive=True) or not is_valid_finite_number(self.peak_equity, strictly_positive=True):
            return 100.0  # Fail-closed peak drawdown
        return max(0.0, (self.peak_equity - self.current_equity) / self.peak_equity * 100)

    @property
    def in_recovery(self)-> bool:  return self.recovery_left > 0
    @property
    def win_rate(self)   -> float: return self.total_wins/max(self.total_trades,1)

    def _save(self):
        try:
            data = {
                "current_equity":self.current_equity,"peak_equity":self.peak_equity,
                "day_start":self.day_start,"week_start":self.week_start,
                "consec_losses":self.consec_losses,"consec_wins":self.consec_wins,
                "recovery_left":self.recovery_left,"total_trades":self.total_trades,
                "total_wins":self.total_wins,"total_losses":self.total_losses,
            }
            for k in ["current_equity", "peak_equity", "day_start", "week_start"]:
                if not is_valid_finite_number(data[k], strictly_positive=True):
                    raise ValueError(f"Refusing to serialize non-positive/finite {k}: {data[k]}")
            atomic_write_json(self._path, data, indent=2, allow_nan=False)
        except Exception as exc:
            log.error(f"AccountState: save failed ({exc})")
            raise

    def _load(self):
        if not os.path.exists(self._path):
            return
        try:
            with open(self._path,"r") as f: s=json.load(f)
            ce = s.get("current_equity")
            pe = s.get("peak_equity")
            ds = s.get("day_start")
            ws = s.get("week_start")
            for val, name in [(ce, "current_equity"), (pe, "peak_equity"), (ds, "day_start"), (ws, "week_start")]:
                if not is_valid_finite_number(val, strictly_positive=True):
                    raise ValueError(f"Invalid non-positive or non-finite {name}: {val}")
            self.current_equity= float(ce)
            self.peak_equity   = float(pe)
            self.day_start     = float(ds)
            self.week_start    = float(ws)
            self.consec_losses = int(s.get("consec_losses",0))
            self.consec_wins   = int(s.get("consec_wins",  0))
            self.recovery_left = int(s.get("recovery_left",0))
            self.total_trades  = int(s.get("total_trades", 0))
            self.total_wins    = int(s.get("total_wins",   0))
            self.total_losses  = int(s.get("total_losses", 0))
        except Exception as _load_exc:
            ts_suffix = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
            corrupted_path = f"{self._path}.corrupted.{ts_suffix}"
            try:
                import shutil
                shutil.copyfile(self._path, corrupted_path)
                log.critical(f"AccountState: CORRUPTED state file preserved to {corrupted_path}")
            except Exception: pass
            log.critical(f"AccountState: failed to load persisted state ({_load_exc}). Refusing silent reset. Halting paper execution.")
            PAPER_HALT.activate(f"CORRUPTED_ACCOUNT_STATE: {_load_exc} (backup: {corrupted_path})")


class PositionSizer:
    def __init__(self, cfg: dict):
        self.risk_pct    = cfg.get("risk_pct",        0.010)
        self.max_pct     = cfg.get("max_position_pct",0.050)
        self.sl_mult     = cfg.get("atr_sl_multiple", 2.0)
        self.rr_min      = cfg.get("rr_minimum",      1.5)
        self.norm_atr    = 0.008

    def calculate(self, entry:float, direction:int, atr:float,
                  equity:float, win_rate:float=0.55, in_recovery:bool=False) -> dict:
        if (not is_valid_finite_number(entry, strictly_positive=True) or
            not is_valid_finite_number(atr, strictly_positive=True) or
            not is_valid_finite_number(equity, strictly_positive=True) or
            direction not in (1, -1) or
            not is_valid_finite_number(win_rate, positive_only=True)):
            return self._zero("invalid inputs")
        sd  = self.sl_mult * atr
        td  = sd * self.rr_min
        sdp = sd/entry; tdp = td/entry
        sp  = entry-sd  if direction==1 else entry+sd
        tp  = entry+td  if direction==1 else entry-td
        rr  = td/sd
        risk_usd       = equity * self.risk_pct
        sz_risk        = risk_usd / sdp
        act_atr_pct    = atr/entry
        vs             = min(1.0,(self.norm_atr/max(act_atr_pct,1e-6))**0.5)
        sz_vol         = sz_risk * vs
        lr             = max(0.0, min(1.0, win_rate))
        fk             = max(0.0, (lr*rr-(1-lr))/rr)
        sz_kelly       = equity * min(fk*0.25, self.max_pct)
        sz_cap         = equity * self.max_pct
        if in_recovery:
            sz_risk*=0.5; sz_vol*=0.5; sz_kelly*=0.5
        sizes = {"risk":max(0.0,sz_risk),"vol":max(0.0,sz_vol),"kelly":max(0.0,sz_kelly),"cap":max(0.0,sz_cap)}
        final = min(sizes.values()); binding=min(sizes,key=sizes.get)
        units = final/entry
        act_risk = final*sdp
        if (not is_valid_finite_number(final, positive_only=True) or
            not is_valid_finite_number(units, positive_only=True) or
            not is_valid_finite_number(sp, strictly_positive=True)):
            return self._zero("non-finite risk output")
        return {
            "position_size_usd":   round(final,2),
            "position_size_units": round(units,6),
            "position_size_pct":   round(final/equity*100,3),
            "stop_price":          round(sp,2),
            "target_price":        round(tp,2),
            "stop_distance_pct":   round(sdp*100,4),
            "target_distance_pct": round(tdp*100,4),
            "risk_reward_ratio":   round(rr,2),
            "equity_at_risk_usd":  round(act_risk,2),
            "equity_at_risk_pct":  round(act_risk/equity*100,4),
            "sizing_method":       binding,
        }

    def _zero(self, r): return {
        "position_size_usd":0,"position_size_units":0,"position_size_pct":0,
        "stop_price":0,"target_price":0,"stop_distance_pct":0,
        "target_distance_pct":0,"risk_reward_ratio":0,"equity_at_risk_usd":0,
        "equity_at_risk_pct":0,"sizing_method":f"zero:{r}"}


class DrawdownProtector:
    def __init__(self, cfg: dict):
        self.daily_lim  = cfg.get("daily_limit_pct",   3.0)
        self.weekly_lim = cfg.get("weekly_limit_pct",  7.0)
        self.circuit    = cfg.get("circuit_breaker",  15.0)
        self._manual_lock = False

    def evaluate(self, acct: AccountState) -> dict:
        if not is_valid_finite_number(acct.current_equity, strictly_positive=True) or not is_valid_finite_number(acct.peak_equity, strictly_positive=True):
            return {"state":"locked","locked":True,"mult":0.0,"cb":True,
                    "reason":f"INVALID_FINANCIAL_NUMERIC: non-finite or non-positive equity ({acct.current_equity})"}
        dd   = acct.peak_dd; daily=acct.daily_pnl; weekly=acct.weekly_pnl
        if not is_valid_finite_number(dd, positive_only=True) or not is_valid_finite_number(daily) or not is_valid_finite_number(weekly):
            return {"state":"locked","locked":True,"mult":0.0,"cb":True,
                    "reason":f"INVALID_FINANCIAL_NUMERIC: non-finite drawdown/pnl (dd={dd}, daily={daily}, weekly={weekly})"}
        if dd >= self.circuit or self._manual_lock:
            return {"state":"locked","locked":True,"mult":0.0,"cb":True,
                    "reason":f"CIRCUIT BREAKER {dd:.1f}% drawdown"}
        if abs(min(0.0,daily)) >= self.daily_lim:
            return {"state":"locked","locked":True,"mult":0.0,"cb":False,
                    "reason":f"Daily limit {daily:.2f}% (limit -{self.daily_lim}%)"}
        if abs(min(0.0,weekly)) >= self.weekly_lim:
            return {"state":"locked","locked":True,"mult":0.0,"cb":False,
                    "reason":f"Weekly limit {weekly:.2f}% (limit -{self.weekly_lim}%)"}
        if acct.in_recovery:
            return {"state":"recovery","locked":False,"mult":0.5,"cb":False,
                    "reason":f"Recovery: {acct.recovery_left} reduced-size trades remaining"}
        if abs(min(0.0,daily))>=self.daily_lim*0.6 or acct.consec_losses>=2:
            return {"state":"caution","locked":False,"mult":0.75,"cb":False,
                    "reason":f"Caution: daily {daily:.2f}% | losses {acct.consec_losses}"}
        return {"state":"normal","locked":False,"mult":1.0,"cb":False,"reason":"All limits healthy"}

    def lock(self):  self._manual_lock=True
    def unlock(self):self._manual_lock=False


class RiskManager:
    def __init__(self, cfg: dict):
        self.cfg       = cfg
        self.account   = AccountState(cfg.get("initial_equity",10_000))
        self.sizer     = PositionSizer(cfg)
        self.protector = DrawdownProtector(cfg)
        self._positions: Dict[str,dict] = {}
        log.info(f"RiskManager ready | equity=${self.account.current_equity:,.0f}")

    def evaluate(self, df: pd.DataFrame, expert: dict,
                 asset: str = "BTC/USDT") -> RiskReport:
        r = RiskReport()
        self.account.check_resets()
        signal    = expert.get("final_signal","HOLD")
        direction = int(expert.get("direction",0))
        confidence= float(expert.get("confidence",0))
        r.daily_pnl_pct       = round(self.account.daily_pnl,2)
        r.weekly_pnl_pct      = round(self.account.weekly_pnl,2)
        r.drawdown_pct        = round(self.account.peak_dd,2)
        r.daily_remaining_pct = round(self.protector.daily_lim + self.account.daily_pnl,2)
        r.consecutive_losses  = self.account.consec_losses
        r.recovery_mode       = self.account.in_recovery
        if signal not in ("BUY","SELL") or direction==0:
            r.protection_reason = f"No trade signal ({signal})"
            r.account_state = self.protector.evaluate(self.account)["state"]
            return r
        prot = self.protector.evaluate(self.account)
        r.account_state  = prot["state"]
        r.circuit_breaker= prot["cb"]
        if prot["locked"]:
            r.trade_allowed=False; r.protection_reason=prot["reason"]; r.risk_score=100; return r
        mult = prot["mult"]
        row = df.iloc[-1]
        ep_raw  = row.get("close", 0)
        atr_raw = row.get("atr14", 0)
        ar_raw  = row.get("atr_ratio")
        ar = float(1.0 if ar_raw is None else ar_raw)
        if not is_valid_finite_number(ep_raw, strictly_positive=True) or not is_valid_finite_number(atr_raw, strictly_positive=True) or not is_valid_finite_number(ar, strictly_positive=True):
            r.trade_allowed=False; r.protection_reason="Invalid price/ATR/ATRratio"; return r
        ep = float(ep_raw)
        atr = float(atr_raw)
        r.entry_price = ep
        # RC2 (found while validating the end-to-end fixture): the observed win
        # rate of a FRESH account is 0/0 -> 0.0, which makes the Kelly term 0 and
        # therefore the position size 0 (clamped to 1e-06 units, ~$0.03) until a
        # first win -- and one early loss would keep it there. A win rate measured
        # on a handful of trades is noise, so the neutral prior (the sizer's own
        # default, 0.55) is used until `kelly_min_trades` closed trades exist
        # (default 10). Established losing records still reduce size exactly as before.
        _min_n = int(self.cfg.get("kelly_min_trades", 10))
        _wr = self.account.win_rate if self.account.total_trades >= _min_n else 0.55
        sz = self.sizer.calculate(ep, direction, atr, self.account.current_equity,
                                   _wr, self.account.in_recovery)
        final_usd   = sz["position_size_usd"]   * mult
        final_units = sz["position_size_units"]  * mult
        if not is_valid_finite_number(final_usd, strictly_positive=True) or not is_valid_finite_number(final_units, strictly_positive=True):
            r.trade_allowed = False
            r.protection_reason = f"Invalid/zero computed size (usd={final_usd}, units={final_units})"
            return r
        r.position_size_usd    = round(final_usd,2)
        r.position_size_units  = round(final_units,6)
        r.position_size_pct    = round(final_usd/max(self.account.current_equity,1)*100,3)
        r.stop_price           = sz["stop_price"]
        r.target_price         = sz["target_price"]
        r.stop_distance_pct    = sz["stop_distance_pct"]
        r.target_distance_pct  = sz["target_distance_pct"]
        r.risk_reward_ratio    = sz["risk_reward_ratio"]
        r.equity_at_risk_usd   = round(final_usd*sz["stop_distance_pct"]/100,2)
        r.equity_at_risk_pct   = round(r.equity_at_risk_usd/max(self.account.current_equity,1)*100,4)
        r.sizing_method        = sz["sizing_method"]
        # Quality checks
        passed,failed = [],[]
        (passed if sz["risk_reward_ratio"]>=self.cfg.get("min_rr",1.5) else failed).append(
            f"R:R {sz['risk_reward_ratio']:.2f}")
        (passed if self.sizer.sl_mult<=self.cfg.get("max_stop_atr",3.0) else failed).append(
            f"StopATR {self.sizer.sl_mult:.1f}x")
        (passed if ar<=self.cfg.get("max_atr_ratio",3.5) else failed).append(
            f"ATRratio {ar:.1f}x")
        (passed if confidence>=self.cfg.get("min_confidence",65) else failed).append(
            f"Conf {confidence:.0f}%")
        r.checks_passed=passed; r.checks_failed=failed
        if failed:
            r.trade_allowed=False; r.protection_reason=f"Quality: {' | '.join(failed)}"; r.risk_score=70; return r
        # Phase 4 (final remediation pass, BUG-006, part 2): this check
        # is intentionally NOT a cross-symbol portfolio check, despite
        # its original name suggesting otherwise. self._positions is
        # local to THIS RiskManager instance, which is one-per-worker
        # under MultiSymbolScanner (or the sole instance in standalone
        # CLI mode) -- record_open()/record_close() are only ever
        # called with THIS worker's own single asset, so this dict has
        # at most one entry, ever. The genuine cross-symbol exposure
        # check is PortfolioExposureGuardian, gated authoritatively at
        # the scanner level (MultiSymbolRanker.select_and_execute())
        # BEFORE a worker is even invoked -- see that class for the
        # real portfolio-wide logic. This check's actual, honest
        # purpose is a same-symbol repeat-entry sanity guard: it stops
        # THIS worker from sizing a new trade so large that, combined
        # with a position of its own it may already be tracking, it
        # would alone exceed the configured total-risk figure. Kept
        # (not removed) because it's the only exposure guard that
        # exists at all in standalone single-symbol CLI mode, where
        # there is no scanner and therefore no PortfolioExposureGuardian
        # in play -- but mislabeling it "Portfolio risk limit" invited
        # exactly the "which of these two ledgers is authoritative?"
        # confusion the independent review flagged. Previously named
        # "Portfolio risk limit"; renamed to be honest about its scope.
        tot_risk = sum(p.get("risk_pct",0) for p in self._positions.values())
        if tot_risk + r.equity_at_risk_pct > self.cfg.get("max_total_risk",5):
            r.trade_allowed=False; r.protection_reason=f"Same-symbol risk guard (worker-local)"; r.risk_score=55; return r
        dp = min(abs(self.account.daily_pnl)/max(self.protector.daily_lim,0.01),1)
        vp = min(ar/max(self.cfg.get("max_atr_ratio",3.5),0.01),1)
        sp = min(self.account.consec_losses/3,1)
        r.risk_score     = round(dp*30+vp*25+sp*20+r.drawdown_pct/self.protector.circuit*25,1)
        r.trade_allowed  = True
        r.protection_reason = f"Approved | state:{r.account_state} | risk:{r.risk_score:.0f}/100"
        return r

    def record_open(self, asset: str, risk_pct: float):
        """
        STAGE V FIX (Finding #5): previously, self._positions was
        declared, read from (the "Portfolio risk limit" check in
        evaluate() above), and popped from in record_close() -- but
        NOTHING ever added an entry to it. tot_risk in evaluate() was
        therefore always 0, meaning the internal cumulative-risk check
        could never actually block a trade regardless of how many
        positions were genuinely open. Root cause: the "add" half of
        this add/remove lifecycle was never implemented, likely a
        leftover from before PortfolioExposureGuardian existed to cover
        the same ground at the multi-symbol level. This method must be
        called (from _execute(), immediately after a position is
        confirmed open) with the ACTUAL risk_pct used for that specific
        trade, so the internal check becomes a real, functioning second
        line of defense rather than a structurally-inert one.
        """
        self._positions[asset] = {"risk_pct": float(risk_pct),
                                  "opened_at": datetime.utcnow().isoformat()}

    def record_close(self, pnl_usd:float, won:bool, asset:str="BTC/USDT"):
        self.account.update(pnl_usd, won)
        self._positions.pop(asset, None)

    def status(self) -> dict:
        p = self.protector.evaluate(self.account)
        return {"equity":f"${self.account.current_equity:,.2f}",
                "daily_pnl":f"{self.account.daily_pnl:+.2f}%",
                "weekly_pnl":f"{self.account.weekly_pnl:+.2f}%",
                "peak_dd":f"{self.account.peak_dd:.2f}%",
                "consec_losses":self.account.consec_losses,
                "recovery":self.account.in_recovery,
                "trades":self.account.total_trades,
                "win_rate":f"{self.account.win_rate*100:.1f}%",
                "state":p["state"]}


# ═══════════════════════════════════════════════════════════════════════
# §14  EXECUTION ENGINE — ccxt bracket orders, dry-run, kill switch
# ═══════════════════════════════════════════════════════════════════════
class OrderState:
    """
    Explicit order lifecycle states (final remediation pass, Phase 3).
    Replaces the interim fix's implicit "did fetch_order confirm a fill,
    yes/no" logic with a real state machine whose central rule is:

        UNKNOWN EXECUTION STATE = NO BLIND RETRY.

    If a submission attempt raises an exception, we do NOT know whether
    the exchange received and accepted it before the response was lost
    -- that ambiguity is itself a state (SUBMITTED_UNKNOWN), not a
    failure. The interim fix's `_check_prior_fill` fell back to a blind
    retry whenever the status check itself couldn't get a definitive
    answer (unsupported/unavailable/erroring) -- which reintroduces
    exactly the duplicate-order risk BUG-002 was about. Fixed here: an
    order that cannot be confirmed one way or the other stays
    SUBMITTED_UNKNOWN and is never retried automatically; it is
    returned as a failure that says so explicitly, persisted to disk so
    it survives a process restart, and requires either a successful
    reconciliation (next status check attempt) or an operator's manual
    review before that client_order_id's fate is resolved.
    """
    NEW               = "NEW"
    SUBMITTING        = "SUBMITTING"
    SUBMITTED_UNKNOWN = "SUBMITTED_UNKNOWN"
    FILLED            = "FILLED"
    PARTIALLY_FILLED  = "PARTIALLY_FILLED"
    REJECTED          = "REJECTED"
    CANCELLED         = "CANCELLED"
    FAILED_CONFIRMED  = "FAILED_CONFIRMED"


@dataclass
class OrderResult:
    success:       bool  = False
    order_id:      str   = ""
    client_order_id: str = ""
    state:         str   = "NEW"
    symbol:        str   = ""
    side:          str   = ""
    order_type:    str   = ""
    requested_qty: float = 0.0
    filled_qty:    float = 0.0
    avg_price:     float = 0.0
    fee_usd:       float = 0.0
    slippage_pct:  float = 0.0
    is_dry_run:    bool  = True
    error:         str   = ""
    raw:           dict  = field(default_factory=dict)
    timestamp:     str   = field(default_factory=lambda: datetime.utcnow().isoformat())


class PaperOnlyReleaseError(RuntimeError):
    """
    RELEASE-SAFETY FIX (paper-only release phase). This build is
    explicitly scoped to public market data + fully simulated execution
    only. Raised by ExecutionEngine.__init__ whenever it is asked to
    construct in a mode (dry_run=False, with or without testnet=True)
    that would otherwise initialize a real ccxt exchange client capable
    of submitting an actual order -- real or exchange-testnet. This is
    enforced at the deepest layer that can actually reach an exchange
    (ExecutionEngine._init_exchange), not only at the app.py/API layer,
    so it cannot be bypassed by constructing QuantexUltimate/
    ExecutionEngine directly, by a different orchestration script, or by
    the legacy standalone CLI entry point. The app.py-level floor
    (forcing dry_run back to True unless QUANTEX_ALLOW_LIVE_TRADING and
    QUANTEX_API_TOKEN are both set) is unrelated to and unaffected by
    this check -- this is a second, independent, lower-level boundary,
    not a replacement for it.
    """
    pass


class LegacyLoopUnsupportedError(RuntimeError):
    """
    Raised by QuantexUltimate.run() -- the legacy single-symbol live loop
    (`python quantex_engine.py` with no mode flag). That loop evaluates
    whatever the exchange returns as the newest candle, INCLUDING a candle
    that is still forming; only the app.py / MultiSymbolScanner /
    SymbolWorker path applies the closed-candle gate. Rather than carry a
    second, ungated trading path, this release refuses to start it.
    """
    pass


class ExecutionSimulationError(RuntimeError):
    """
    Raised when the paper-execution simulator cannot produce a defensible
    simulated fill (bad inputs, missing post-delay price, impossible
    price, ...). CONTRACT (RC2, audit F-03): the caller must treat this as
    "NO FILL" -- skip the entry, record a structured rejection, change no
    position/balance -- and must NEVER substitute the signal price with
    zero costs.
    """


class PaperExecutionHalt:
    """
    ONE authoritative, process-wide halt for NEW simulated fills (RC2, audit
    F-06). Every route that can create a simulated fill --
    ExecutionEngine.place_order / place_bracket and BrokerAdapter paper
    fills (the strategy path) -- takes `fill_gate()` and creates the fill
    while HOLDING the same lock that `activate()` needs. Therefore:

      * once activate() has returned, no new fill can be accepted anywhere
        (a fill already inside the gate completes first; activate() waits
        for it -- there is no window between "halt acknowledged" and a new
        fill);
      * existing simulated positions are NOT closed, deleted or altered by
        a halt. They stay open and continue to be managed by the normal
        stop/target resolution on each closed candle (that is position
        management, not a new order). status() reports the halt; positions
        are reported by the normal status/trade endpoints.
      * release() is explicit and auditable: it requires a non-empty
        reason, and every halt/release is appended to logs/execution_halt.jsonl
        (best effort) and kept in memory history.

    There is no exchange in this release, therefore nothing is ever
    cancelled on an exchange when halting. The halt state is per process: a
    restart starts un-halted (the scanner is not running after a restart
    either); the audit file records every transition.
    """

    def __init__(self):
        self._lock = threading.RLock()
        self._halted = False
        self._since: Optional[str] = None
        self._reason = ""
        self._source = ""
        self._history: deque = deque(maxlen=200)
        self._log_dir = os.path.join(os.path.abspath(os.getcwd()), "logs")

    @property
    def halted(self) -> bool:
        return self._halted

    def _record(self, action: str, source: str, reason: str) -> dict:
        ev = {"ts": datetime.utcnow().isoformat(), "action": action,
              "source": source, "reason": reason}
        self._history.append(ev)
        try:
            os.makedirs(self._log_dir, exist_ok=True)
            append_jsonl_bounded(os.path.join(self._log_dir, "execution_halt.jsonl"), ev)
        except OSError as exc:      # auditing must never prevent a halt
            log.error(f"PaperExecutionHalt: audit write failed: {exc}")
        return ev

    def activate(self, source: str, reason: str = "") -> dict:
        with self._lock:
            was = self._halted
            self._halted = True
            if not was:
                self._since = datetime.utcnow().isoformat()
            self._source, self._reason = source or "unknown", reason or ""
            self._record("halt" if not was else "halt_repeat", self._source, self._reason)
        log.critical(f"PAPER EXECUTION HALTED by {source}: {reason or '(no reason given)'} "
                     f"-- no new simulated fills will be accepted; existing paper "
                     f"positions are left open")
        return self.status()

    def release(self, source: str, reason: str) -> dict:
        if not str(reason or "").strip():
            raise ValueError("PaperExecutionHalt.release requires a non-empty reason "
                             "(release must be explicit and auditable)")
        with self._lock:
            was = self._halted
            self._halted = False
            self._since = None
            self._record("release" if was else "release_noop", source or "unknown", reason)
        log.warning(f"PAPER EXECUTION HALT RELEASED by {source}: {reason}")
        return self.status()

    @contextmanager
    def fill_gate(self):
        """`with PAPER_HALT.fill_gate() as allowed:` -- create the fill only
        if `allowed`, and do it INSIDE the with-block (the lock is held)."""
        with self._lock:
            yield (not self._halted)

    def refusal_text(self) -> str:
        return (f"KILL SWITCH ACTIVE: paper execution is halted since {self._since} "
                f"by {self._source} ({self._reason or 'no reason given'})")

    def status(self) -> dict:
        with self._lock:
            return {"halted": self._halted, "since": self._since, "source": self._source,
                    "reason": self._reason, "history": list(self._history)[-20:]}


PAPER_HALT = PaperExecutionHalt()


class ExecutionEngine:
    """
    Autonomous trade execution via ccxt.
    Default: dry_run=True (logs orders, never sends to exchange).
    testnet=True: uses Binance SPOT testnet (fake money).
    live=True + dry_run=False: REAL money. Use with extreme caution.

    PAPER-ONLY RELEASE: this class contains NO exchange order, cancel or
    authenticated-client code (P0 hardening). dry_run=False raises
    PaperOnlyReleaseError at construction; dry_run is a read-only property;
    the former live helpers are refusing stubs. The exchange-order retry/
    idempotency protocol was REMOVED from the runtime (RC2, audit F-01); a
    test-only reference model lives in tests/_reference_order_protocol.py.

    Supports: market orders, limit orders, bracket (SL+TP), kill switch.
    """

    def __init__(self, cfg: dict):
        self.cfg      = cfg
        # PAPER-ONLY RELEASE (P0 hardening): fail loudly, before anything
        # else, if asked for anything but paper. There is no exchange
        # execution code left in this class at all (see the refusing
        # stubs below), so no flag, attached object or tampered attribute
        # can turn this into an order-submitting engine.
        if not cfg.get("dry_run", True):
            raise PaperOnlyReleaseError(
                "Real/testnet execution is disabled in this paper-only "
                "release. ExecutionEngine was constructed with "
                "dry_run=False. This release supports public market data "
                "+ fully simulated paper execution only.")
        # 'testnet' only ever described market-data transport in paper
        # mode; it never selects an execution venue.
        self.testnet  = False
        self._ex      = None           # inert: NOTHING in this class reads it
        self._order_log: deque = deque(maxlen=1000)
        self._order_log_path = state_path("logs/orders.jsonl")
        os.makedirs(os.path.dirname(os.path.abspath(self._order_log_path)) or "logs", exist_ok=True)
        log.info("ExecutionEngine: DRY-RUN (paper-only release)")

    @property
    def _killed(self) -> bool:
        """Read-only view of the ONE shared paper-execution halt (F-06)."""
        return PAPER_HALT.halted

    @property
    def dry_run(self) -> bool:
        """Always True. Read-only: see the setter."""
        return True

    @dry_run.setter
    def dry_run(self, value):
        if value is not True:
            log.critical("Attempt to set ExecutionEngine.dry_run=%r refused: "
                         "this is a paper-only release", value)
            raise PaperOnlyReleaseError(
                "dry_run cannot be changed in this paper-only release.")

    # ── Refused helpers (kept only so any stray caller fails loudly) ──
    # These previously built an authenticated ccxt client, submitted and
    # reconciled real orders. They now touch NOTHING: no exchange object,
    # no network, no attribute of self other than the log.

    def _init_exchange(self):
        raise PaperOnlyReleaseError(
            "ExecutionEngine._init_exchange is disabled: this paper-only "
            "release never builds an order-capable exchange client. Public "
            "market data uses DataFetcher, a separate read-only client.")

    def _place_live(self, *args, **kwargs):
        raise PaperOnlyReleaseError(
            "ExecutionEngine._place_live is disabled in this paper-only release.")

    def _reconcile_order(self, *args, **kwargs):
        raise PaperOnlyReleaseError(
            "ExecutionEngine._reconcile_order is disabled in this paper-only release.")

    # ── Dry-run simulation ────────────────────────────────────────────

    def _simulate_order(self, symbol:str, side:str, qty:float,
                        otype:str, price:float=0) -> OrderResult:
        if not isinstance(symbol, str) or not symbol.strip():
            return OrderResult(success=False, error="Invalid symbol",
                               symbol=str(symbol or ""), side=str(side or ""), is_dry_run=True)
        if not isinstance(side, str) or side.strip().upper() not in ("BUY", "SELL"):
            return OrderResult(success=False, error=f"Invalid order side: {side!r} (expected BUY or SELL)",
                               symbol=symbol, side=str(side or ""), is_dry_run=True)
        side_norm = side.strip().upper()
        if not is_valid_finite_number(qty, strictly_positive=True):
            return OrderResult(success=False, error=f"Invalid order quantity: {qty!r}",
                               symbol=symbol, side=side.strip(), is_dry_run=True)
        if not is_valid_finite_number(price, strictly_positive=True):
            return OrderResult(success=False, error=f"Invalid order price: {price!r}",
                               symbol=symbol, side=side.strip(), is_dry_run=True)
        # The fill is created INSIDE the shared halt gate (F-06): no fill can
        # be accepted once PAPER_HALT.activate() has returned.
        with PAPER_HALT.fill_gate() as allowed:
            if not allowed:
                return OrderResult(success=False, error=PAPER_HALT.refusal_text(),
                                   symbol=symbol, side=side.strip(), is_dry_run=True)
            slippage = self.cfg.get("bt_slippage", 0.0005)
            fee_rate = self.cfg.get("bt_commission", 0.001)
            px = float(price)
            q  = float(qty)
            if side_norm == "BUY":
                fill_price = px * (1 + slippage)
            else:
                fill_price = px * (1 - slippage)
            fee = q * fill_price * fee_rate
            result = OrderResult(
                success=True, order_id=f"DRY_{int(time.time()*1000)}",
                symbol=symbol, side=side.strip(), order_type=otype,
                requested_qty=q, filled_qty=q,
                avg_price=fill_price, fee_usd=fee,
                slippage_pct=slippage*100, is_dry_run=True)
        self._log_order(result)
        log.info(f"[DRY-RUN] {side_norm} {q:.6f} {symbol} @ {fill_price:.2f} | fee=${fee:.2f}")
        return result

    # ── Public API ────────────────────────────────────────────────────

    def place_order(self, symbol:str, side:str, qty:float,
                    otype:str="market", price:float=0) -> OrderResult:
        # Paper-only: the one and only execution path is the simulator, and
        # it consults the shared halt at the moment the fill is created.
        return self._simulate_order(symbol, side, qty, otype, price)

    def place_bracket(self, symbol:str, side:str, qty:float,
                      entry:float, stop:float, target:float) -> dict:
        """Simulated entry + stop-loss + take-profit placeholders only."""
        if PAPER_HALT.halted:
            return {"success":False, "error":PAPER_HALT.refusal_text()}
        if not is_valid_finite_number(stop, strictly_positive=True) or not is_valid_finite_number(target, strictly_positive=True):
            return {"success":False, "error":f"Invalid bracket levels: stop={stop!r}, target={target!r}"}
        entry_r = self.place_order(symbol, side, qty, "market", entry)
        if not entry_r.success:
            return {"success":False, "entry":entry_r, "error":entry_r.error or "Entry failed"}
        results = {"success":True, "entry":entry_r,
                   "stop_loss":   f"DRY_SL_{stop:.2f}",
                   "take_profit": f"DRY_TP_{target:.2f}"}
        log.info(f"BRACKET: entry={entry_r.avg_price:.2f} SL={stop:.2f} TP={target:.2f}")
        return results

    def emergency_kill(self, reason: str = "ExecutionEngine.emergency_kill() called"):
        """Halt ALL new simulated fills application-wide (the shared
        PAPER_HALT). Existing paper positions are left open. Paper-only:
        there is no exchange, so nothing is cancelled anywhere."""
        PAPER_HALT.activate("ExecutionEngine.emergency_kill", reason)

    def release_kill(self, reason: str = "ExecutionEngine.release_kill() called"):
        """Explicit, audited release of the shared halt."""
        PAPER_HALT.release("ExecutionEngine.release_kill", reason)

    def get_balance(self) -> Optional[float]:
        """No authenticated exchange client exists in this release."""
        return None

    def _log_order(self, r: OrderResult):
        entry = asdict(r)
        self._order_log.append(entry)
        try:
            append_jsonl_bounded(getattr(self, "_order_log_path", state_path("logs/orders.jsonl")), entry)
        except OSError: pass


# ═══════════════════════════════════════════════════════════════════════
# §15  ALERT ENGINE — Telegram, sound, cooldown, audit log
# ═══════════════════════════════════════════════════════════════════════
class AlertLevel:
    CRITICAL="CRITICAL"; HIGH="HIGH"; MEDIUM="MEDIUM"; INFO="INFO"
    COOLDOWNS = {"CRITICAL":5,"HIGH":20,"MEDIUM":45,"INFO":120}


class CooldownManager:
    def __init__(self):
        self._sent: Dict[str,str] = {}
        self._path = state_path("brain_data/cooldowns.json")
        os.makedirs(os.path.dirname(os.path.abspath(self._path)) or "brain_data", exist_ok=True)
        self._load()

    def allowed(self, asset:str, signal:str, grade:str, level:str) -> Tuple[bool,str]:
        if level == AlertLevel.CRITICAL:
            return True, "CRITICAL bypasses cooldown"
        key = hashlib.md5(f"{asset}:{signal}:{grade}".encode()).hexdigest()[:12]
        cd  = AlertLevel.COOLDOWNS.get(level,60)
        if key in self._sent:
            elapsed = (datetime.utcnow()-datetime.fromisoformat(self._sent[key])).total_seconds()/60
            if elapsed < cd:
                return False, f"Cooldown: {cd-elapsed:.0f}m remaining"
        return True, "ok"

    def mark(self, asset:str, signal:str, grade:str):
        key = hashlib.md5(f"{asset}:{signal}:{grade}".encode()).hexdigest()[:12]
        self._sent[key] = datetime.utcnow().isoformat()
        cutoff = datetime.utcnow() - timedelta(hours=4)
        self._sent = {k:v for k,v in self._sent.items()
                      if datetime.fromisoformat(v)>cutoff}
        self._save()

    def _save(self):
        try:
            with open(self._path,"w") as f: json.dump(self._sent,f)
        except OSError: pass

    def _load(self):
        try:
            if os.path.exists(self._path):
                with open(self._path,"r") as f: self._sent=json.load(f)
        except Exception: self._sent={}


class TelegramConnector:
    URL = "https://api.telegram.org/bot{token}/sendMessage"
    def __init__(self, token:str="", chat_id:str=""):
        self.token   = token   or os.environ.get("QUANTEX_TG_TOKEN","")
        self.chat_id = chat_id or os.environ.get("QUANTEX_TG_CHAT","")
        self.enabled = bool(self.token and self.chat_id)

    def send(self, text:str) -> bool:
        if not self.enabled or not REQUESTS_OK:
            return False
        try:
            r = requests.post(
                self.URL.format(token=self.token),
                data={"chat_id":self.chat_id,"text":text,"parse_mode":"Markdown"},
                timeout=10)
            return r.status_code == 200
        except Exception as exc:
            msg = redact_secrets(str(exc))
            if self.token and len(self.token) >= 6:
                msg = msg.replace(self.token, "[REDACTED]")
            log.warning(f"Telegram: {msg}")
            return False


def _build_signal_msg(expert:dict, risk:RiskReport, asset:str) -> str:
    sig  = expert.get("final_signal","?")
    conf = expert.get("confidence",0)
    gr   = expert.get("grade","?")
    reg  = expert.get("regime","?").upper()
    smc  = expert.get("smc_score",0)
    ai   = expert.get("ai_score",0)
    mom  = expert.get("momentum_score",0)
    fg   = expert.get("fear_greed",50)
    mst  = expert.get("market_state","?")
    hwr  = expert.get("hist_win_rate",None)
    nm   = expert.get("memory_count",0)
    tr   = expert.get("transition_risk",0)
    em   = {"A+":"⭐⭐","A":"⭐","B":"🔸","C":"🔻"}.get(gr,"")
    de   = "🟢" if sig=="BUY" else "🔴"
    ts   = datetime.utcnow().strftime("%H:%M:%S UTC")
    lines = [
        f"{de} *QUANTEX {gr} SIGNAL* {em}",
        f"{'━'*28}",
        f"*{sig} — {asset}*",
        f"",
        f"📊 *SIGNAL*",
        f"  Confidence: {conf:.1f}%  |  Grade: {gr}",
        f"  Regime: {reg}  |  F/G: {fg:.0f} ({mst})",
    ]
    if risk.trade_allowed:
        lines += [
            f"",
            f"💰 *LEVELS*",
            f"  Entry:  ${risk.entry_price:,.2f}",
            f"  Stop:   ${risk.stop_price:,.2f}  (−{risk.stop_distance_pct:.2f}%)",
            f"  Target: ${risk.target_price:,.2f}  (+{risk.target_distance_pct:.2f}%)",
            f"  R:R     1:{risk.risk_reward_ratio:.2f}",
            f"",
            f"🛡 *RISK*  {risk.equity_at_risk_pct:.2f}% equity  |  {risk.account_state.upper()}",
        ]
    lines += [
        f"",
        f"🧠 *ENGINES*  SMC:{smc:.0f}  AI:{ai:.0f}  Mom:{mom:.0f}",
    ]
    if hwr is not None:
        lines.append(f"📚 Memory WR: {hwr:.0%} ({nm} trades)")
    if tr > 30:
        lines.append(f"⚠️ Transition risk: {tr:.0f}%")
    lines += [f"", f"{'━'*28}", f"🕐 {ts}  •  QUANTEX OS"]
    return "\n".join(lines)


class AlertEngine:
    def __init__(self, cfg: dict):
        self.cfg      = cfg
        self.tg       = TelegramConnector(cfg.get("telegram_token",""), cfg.get("telegram_chat",""))
        self.cooldown = CooldownManager()
        self._grade_rank = {"A+":3,"A":2,"B":1,"C":0}
        self._log_path   = state_path("logs/alerts.jsonl")
        os.makedirs(os.path.dirname(os.path.abspath(self._log_path)) or "logs", exist_ok=True)
        log.info(f"AlertEngine ready | Telegram:{'✓' if self.tg.enabled else '✗'}")

    def send_signal(self, expert:dict, risk:RiskReport, asset:str="BTC/USDT") -> bool:
        signal = expert.get("final_signal","HOLD")
        grade  = expert.get("grade","C")
        conf   = expert.get("confidence",0)
        if signal not in ("BUY","SELL") or not risk.trade_allowed:
            return False
        min_gr = self.cfg.get("min_grade","A")
        if self._grade_rank.get(grade,0) < self._grade_rank.get(min_gr,2):
            return False
        level = AlertLevel.CRITICAL if grade=="A+" else AlertLevel.HIGH
        ok, reason = self.cooldown.allowed(asset, signal, grade, level)
        if not ok:
            log.debug(f"Alert suppressed: {reason}"); return False
        msg  = _build_signal_msg(expert, risk, asset)
        sent = self.tg.send(msg)
        self._play_sound(level)
        if sent:
            self.cooldown.mark(asset, signal, grade)
        self._write_log({"level":level,"type":"signal","asset":asset,
                         "signal":signal,"confidence":conf,"grade":grade,
                         "delivered":sent,"ts":datetime.utcnow().isoformat()})
        self._console_print(level, signal, asset, conf, grade)
        return sent

    def send_trade_event(self, event_type: str, symbol: str,
                         direction: int = 0, confidence: float = 0,
                         risk_pct: float = 0, result: str = "",
                         pnl_pct: float = 0):
        """
        Phase E+: dedicated paper-trade notification — distinct from
        send_signal() (which fires on the raw signal). This fires on
        actual trade lifecycle events: OPENED and CLOSED, formatted for
        a quick glance on a phone notification.
        """
        if event_type == "opened":
            side = "LONG" if direction == 1 else "SHORT"
            msg = (f"📈 *Paper Trade Opened*\n{'─'*24}\n"
                  f"{symbol} {side}\nConfidence: {confidence:.0f}%\n"
                  f"Risk: {risk_pct:.2f}%\n"
                  f"🕐 {datetime.utcnow().strftime('%H:%M:%S UTC')}")
        elif event_type == "closed":
            emoji = "✅" if result == "WIN" else "❌"
            msg = (f"{emoji} *Paper Trade Closed*\n{'─'*24}\n"
                  f"{symbol}: {result}\nP&L: {pnl_pct:+.2f}%\n"
                  f"🕐 {datetime.utcnow().strftime('%H:%M:%S UTC')}")
        else:
            return False
        return self.tg.send(msg)

    def send_emergency(self, reason:str, asset:str="SYSTEM"):
        msg = (f"🚨 *QUANTEX EMERGENCY*\n{'━'*28}\n"
               f"Asset: {asset}\n{reason}\n"
               f"{'━'*28}\n🕐 {datetime.utcnow().strftime('%H:%M:%S UTC')}")
        self.tg.send(msg)
        self._play_sound(AlertLevel.CRITICAL)
        self._write_log({"level":"CRITICAL","type":"emergency","asset":asset,
                         "reason":reason,"ts":datetime.utcnow().isoformat()})

    def send_system(self, msg:str, level:str=AlertLevel.INFO):
        if level in (AlertLevel.MEDIUM, AlertLevel.HIGH, AlertLevel.CRITICAL):
            em = {"CRITICAL":"🚨","HIGH":"⚠️","MEDIUM":"ℹ️"}.get(level,"")
            full = f"{em} *QUANTEX {level}*\n{msg}\n🕐 {datetime.utcnow().strftime('%H:%M:%S UTC')}"
            self.tg.send(full)
        log.info(f"[{level}] {msg}")

    def _play_sound(self, level:str):
        try:
            n = {"CRITICAL":5,"HIGH":3,"MEDIUM":1}.get(level,0)
            for _ in range(n):
                print("\a", end="", flush=True)
                time.sleep(0.15)
        except Exception: pass

    def _console_print(self, level:str, signal:str, asset:str, conf:float, grade:str):
        print(f"\n{'═'*50}")
        print(f"  📡 ALERT {level} — {signal} {asset}")
        print(f"  Grade: {grade}  |  Confidence: {conf:.1f}%")
        print(f"{'═'*50}")

    def _write_log(self, entry:dict):
        try:
            append_jsonl_bounded(self._log_path, entry)
        except OSError: pass

    def last_signal_time(self) -> str:
        try:
            with open(self._log_path,"r") as f: lines=f.readlines()
            sigs = [json.loads(l) for l in lines[-50:] if l.strip()
                    if json.loads(l).get("type")=="signal"]
            return sigs[-1]["ts"][:16] if sigs else "none"
        except Exception: return "none"


# ═══════════════════════════════════════════════════════════════════════
# §16  BACKTESTER — walk-forward, Sharpe, Sortino, equity curve, no lookahead
# ═══════════════════════════════════════════════════════════════════════
@dataclass
class BacktestResult:
    total_trades:    int   = 0
    wins:            int   = 0
    losses:          int   = 0
    win_rate:        float = 0.0
    total_return_pct:float = 0.0
    max_drawdown_pct:float = 0.0
    sharpe_ratio:    float = 0.0
    sortino_ratio:   float = 0.0
    expectancy_pct:  float = 0.0
    profit_factor:   float = 0.0
    avg_win_pct:     float = 0.0
    avg_loss_pct:    float = 0.0
    final_equity:    float = 0.0
    initial_equity:  float = 0.0
    equity_curve:    List[float] = field(default_factory=list)
    trades:          List[dict]  = field(default_factory=list)
    degradation_score: float = 0.0  # 0=stable, 100=severe degradation
    walk_forward_results: List[dict] = field(default_factory=list)


class Backtester:
    """
    Historical replay backtester.
    Processes candles one at a time — zero look-ahead bias.
    Simulates realistic slippage, commissions, and SL/TP exits.
    """

    def __init__(self, cfg: dict):
        self.cfg         = cfg
        self.commission = cfg.get("bt_commission", 0.001)
        self.slippage   = cfg.get("bt_slippage",   0.0005)
        self.sl_mult    = cfg.get("atr_sl_multiple",2.0)
        self.rr         = cfg.get("rr_minimum",    1.5)
        # STAGE V FIX (Finding #2, Backtester half): previously sized
        # every position at a hardcoded flat 1% of equity
        # ("(equity*0.01)/abs(entry-stop)"), completely independent of
        # cfg["risk_pct"] and unrelated to the adaptive
        # DynamicRiskEngine/BayesianPositionSizer scheme actually used
        # live. That meant the backtester was testing a strategy that
        # does not exist in production -- a fixed-fractional sizer no
        # live trade has ever used. Now uses the SAME PositionSizer
        # class RiskManager uses live, constructed from the SAME cfg,
        # so backtested trades are sized the way a live trade actually
        # would be (confidence/regime-scaled overlays from
        # DynamicRiskEngine/BayesianPositionSizer are still not
        # replayed here -- see stage_v_validation.py's
        # PipelineParityValidator docstring for why full overlay replay
        # is handled as a separate, explicit validation rather than
        # folded into the backtester itself).
        self.sizer = PositionSizer(cfg)

    def run(self, df: pd.DataFrame, pipeline_fn,
            initial_equity: float = 10_000.0) -> BacktestResult:
        """
        pipeline_fn: callable(df_slice) → dict with keys:
            signal ('BUY','SELL','HOLD'), direction (1/-1/0),
            stop_price, target_price, confidence

        Phase F fix: signals decided on candle i now fill at candle
        i+1's OPEN, not candle i's own close. Filling at the same
        close used to generate the signal implicitly assumes zero
        execution delay — unrealistically optimistic compared to the
        live system, which models real latency via ExecutionSimulator.
        A pending signal that has no next candle (fires on the last
        row of the dataset) is simply dropped rather than filled,
        since no real "next open" exists to fill it at.
        """
        res = BacktestResult(initial_equity=initial_equity, final_equity=initial_equity)
        equity   = initial_equity
        curve    = [equity]
        trades   = []
        position = None
        pending  = None    # Phase F: signal decided, awaiting next-candle open fill
        min_idx  = 250  # need features to be stable

        for i in range(min_idx, len(df)):
            row = df.iloc[i]

            # Phase F: fill any pending signal from the PREVIOUS candle
            # at THIS candle's open — never at the candle that produced
            # the signal, which would be an optimistic same-bar fill.
            if pending is not None and position is None:
                open_px = float(row.get("open", row["close"]))
                sig      = pending["signal"]
                entry    = open_px * (1 + self.slippage * (1 if sig == "BUY" else -1))
                sl_d     = pending["sl_d"]
                tp_d     = pending["tp_d"]
                # Re-anchor the ATR-derived SL/TP distance to the actual
                # fill price rather than reusing the absolute levels
                # computed off the signal candle's close.
                stop = entry - sl_d if sig == "BUY" else entry + sl_d
                tgt  = entry + tp_d if sig == "BUY" else entry - tp_d
                fee  = entry * self.commission
                # STAGE V FIX: real position sizing, not a hardcoded 1%.
                # win_rate uses the running record of trades CLOSED SO
                # FAR in this backtest (never a future trade -- this
                # candle only knows what has already happened, same
                # look-ahead discipline as the rest of this method).
                running_n = len(trades)
                running_wr = (sum(1 for t in trades if t["won"]) / running_n
                             if running_n > 0 else 0.55)  # PositionSizer's own default prior
                sized = self.sizer.calculate(
                    entry, pending["direction"], pending["atr"], equity,
                    win_rate=running_wr, in_recovery=False)
                size_units = (sized["position_size_units"] if sized["position_size_units"] > 0
                             else 0.001)
                position = {
                    "idx": i, "direction": pending["direction"],
                    "entry": entry, "stop": stop, "target": tgt, "fee": fee,
                    "size": size_units,
                    "sizing_method": sized["sizing_method"],
                    "regime": pending["regime"],
                }
                pending = None

            # Check if open position should be closed
            if position is not None:
                closed, pnl = self._check_exit(position, row)
                if closed:
                    equity += pnl
                    won     = pnl > 0
                    trades.append({
                        "entry_idx": position["idx"], "exit_idx": i,
                        "direction": position["direction"],
                        "entry":     position["entry"],
                        "stop":      position["stop"],
                        "target":    position["target"],
                        "exit_price":float(row["close"]),
                        "pnl_pct":  pnl/max(equity,1)*100,
                        "pnl_usd":  pnl, "won": won,
                        "regime":   position.get("regime","unknown"),
                        "sizing_method": position.get("sizing_method","unknown"),
                    })
                    curve.append(equity)
                    position = None

            # Only evaluate a new signal if flat and nothing already pending
            if position is None and pending is None:
                try:
                    result = pipeline_fn(df.iloc[:i+1])
                except Exception:
                    continue
                sig = result.get("signal","HOLD")
                if sig in ("BUY","SELL"):
                    ref_price = float(row["close"])
                    atr   = float(row.get("atr14", ref_price*0.01))
                    sl_d  = self.sl_mult * atr
                    tp_d  = sl_d * self.rr
                    # If the strategy supplied explicit absolute levels,
                    # convert them to distances so they can be re-anchored
                    # to whatever price the next-open fill actually is.
                    if result.get("stop_price") is not None:
                        sl_d = abs(ref_price - float(result["stop_price"]))
                    if result.get("target_price") is not None:
                        tp_d = abs(ref_price - float(result["target_price"]))
                    pending = {
                        "signal": sig, "direction": result.get("direction", 1),
                        "sl_d": sl_d, "tp_d": tp_d, "atr": atr,
                        "confidence": float(result.get("confidence", 50.0)),
                        "regime": str(row.get("regime", "unknown")),
                    }

        # Force-close at end (any still-pending signal with no next
        # candle to fill on is simply discarded, not force-filled)
        if position is not None:

            last = float(df.iloc[-1]["close"])
            pnl  = (last-position["entry"])*position["size"]*position["direction"]
            pnl -= position["fee"] + last*self.commission*position["size"]
            trades.append({"entry_idx":position["idx"],"exit_idx":len(df)-1,
                           "direction":position["direction"],"pnl_usd":pnl,
                           "pnl_pct":pnl/max(equity,1)*100,"won":pnl>0,
                           "exit_price":last,"force_close":True,
                           "regime": position.get("regime","unknown"),
                           "sizing_method": position.get("sizing_method","unknown")})
            equity += pnl
            curve.append(equity)

        res.final_equity   = round(equity, 2)
        res.equity_curve   = [round(v,2) for v in curve]
        res.trades         = trades
        res                = self._compute_stats(res, initial_equity, df)
        res.degradation_score = self._degradation(trades)
        return res

    def _check_exit(self, pos: dict, row) -> Tuple[bool, float]:
        hi = float(row["high"]); lo = float(row["low"])
        op = float(row.get("open", pos["entry"]))
        sz = float(pos["size"]); d  = int(pos["direction"])
        fee_r = self.commission
        entry_fee = float(pos.get("fee", pos["entry"] * fee_r)) * sz
        slip = self.slippage
        if d == 1:   # long
            if lo <= pos["stop"]:
                stop_raw = min(op, pos["stop"])
                exit_fill = stop_raw * (1.0 - slip)
                pnl = (exit_fill - pos["entry"]) * sz - entry_fee - exit_fill * fee_r * sz
                return True, pnl
            if hi >= pos["target"]:
                exit_fill = pos["target"]
                pnl = (exit_fill - pos["entry"]) * sz - entry_fee - exit_fill * fee_r * sz
                return True, pnl
        else:        # short
            if hi >= pos["stop"]:
                stop_raw = max(op, pos["stop"])
                exit_fill = stop_raw * (1.0 + slip)
                pnl = (pos["entry"] - exit_fill) * sz - entry_fee - exit_fill * fee_r * sz
                return True, pnl
            if lo <= pos["target"]:
                exit_fill = pos["target"]
                pnl = (pos["entry"] - exit_fill) * sz - entry_fee - exit_fill * fee_r * sz
                return True, pnl
        return False, 0.0

    def _compute_stats(self, res: BacktestResult, init: float,
                       df: Optional[pd.DataFrame] = None) -> BacktestResult:
        trades = res.trades
        if not trades:
            return res
        pnls  = [t["pnl_usd"] for t in trades]
        wins  = [p for p in pnls if p>0]
        losses= [p for p in pnls if p<=0]
        res.total_trades   = len(trades)
        res.wins           = len(wins)
        res.losses         = len(losses)
        res.win_rate       = round(len(wins)/len(trades)*100,1)
        res.total_return_pct=round((res.final_equity-init)/max(init,1)*100,2)
        res.avg_win_pct    = round(np.mean(wins)/init*100,2)   if wins   else 0
        res.avg_loss_pct   = round(np.mean(losses)/init*100,2) if losses else 0
        res.expectancy_pct = round((res.win_rate/100*abs(res.avg_win_pct) -
                                    (1-res.win_rate/100)*abs(res.avg_loss_pct)),3)
        gross_profit = sum(w for w in wins)
        gross_loss   = abs(sum(l for l in losses))
        res.profit_factor= round(gross_profit/max(gross_loss,0.01),2)
        # Drawdown
        curve = res.equity_curve
        if len(curve) > 1:
            peak   = curve[0]; max_dd = 0.0
            for v in curve:
                if v > peak: peak=v
                dd = (peak-v)/max(peak,1)*100
                if dd > max_dd: max_dd=dd
            res.max_drawdown_pct = round(max_dd,2)
        # Sharpe / Sortino
        # STAGE V FIX (Finding #3, 4th confirmed instance of the same
        # bug already fixed in WalkForwardValidationEngine and
        # InstitutionalAnalyticsDashboard): previously annualized with
        # a fixed sqrt(252), correct only for exactly one trade per
        # calendar day. Now derives the annualization factor from the
        # REAL entry timestamps of the backtested trades via
        # infer_annualization_factor() -- if df isn't supplied (should
        # not happen via the normal run() path, only if this method is
        # called standalone), falls back to sqrt(252) but logs a clear
        # warning rather than silently guessing.
        if len(pnls) > 2:
            rets  = np.array(pnls) / init
            mu    = np.mean(rets); sigma=np.std(rets)
            if df is not None:
                entry_times = []
                for t in trades:
                    try:
                        entry_times.append(df.index[t["entry_idx"]].to_pydatetime())
                    except (IndexError, AttributeError, KeyError):
                        continue
                ann_factor = infer_annualization_factor(entry_times)
            else:
                log.warning("Backtester._compute_stats: no df supplied, cannot "
                           "derive real trade frequency -- falling back to a "
                           "sqrt(252) daily-bars assumption, which may be wrong "
                           "for this timeframe.")
                ann_factor = float(np.sqrt(252))
            res.sharpe_ratio = round(mu/max(sigma,1e-9)*ann_factor,2)
            neg_r = rets[rets<0]; ds=np.std(neg_r) if len(neg_r)>1 else 1e-9
            res.sortino_ratio= round(mu/ds*ann_factor,2)
        return res

    def _degradation(self, trades: List[dict]) -> float:
        """
        STAGE V FIX (Finding #3): previously a raw point-estimate
        comparison (early-half win rate minus late-half win rate,
        scaled by an unexplained constant of 200) with no significance
        test -- meaningless noise could trigger a large reported
        degradation score at typical trade counts. Now runs a real
        two-proportion z-test between the early and late halves and
        only reports a non-zero degradation score if the drop is both
        directionally negative AND statistically significant
        (p < 0.10 -- deliberately a looser bar than 0.05 here, since
        this feeds an early-warning score rather than a hard gate, and
        false negatives on genuine degradation are worse than false
        positives for this specific use).
        """
        if len(trades) < 20:
            return 0.0
        n     = len(trades)
        half  = n // 2
        early_wins, early_n = sum(t["won"] for t in trades[:half]), half
        late_wins, late_n   = sum(t["won"] for t in trades[half:]), n - half
        early_wr = early_wins / early_n
        late_wr  = late_wins / late_n
        drop     = max(0.0, early_wr - late_wr)
        if drop == 0.0:
            return 0.0
        pooled_p = (early_wins + late_wins) / (early_n + late_n)
        se = math.sqrt(pooled_p * (1 - pooled_p) * (1 / early_n + 1 / late_n))
        if se <= 0:
            return 0.0
        z = drop / se
        p_value = 2 * (1 - 0.5 * (1 + math.erf(abs(z) / math.sqrt(2))))
        if p_value >= 0.10:
            return 0.0   # drop is not distinguishable from noise at this sample size
        return round(min(drop * 200, 100), 1)

    # ── Phase E (E5): Regime-segmented replay report ───────────────────
    def regime_breakdown_report(self, result: "BacktestResult") -> dict:
        """
        Answers: "If QUANTEX existed over this historical period, how
        would it have performed broken down by market regime?" Tells
        you when to trust the bot and when to disable it — e.g. strong
        in trend, weak in high volatility.
        """
        trades = result.trades
        if not trades:
            return {"status": "no_trades"}

        by_regime: Dict[str, dict] = {}
        for t in trades:
            r = t.get("regime", "unknown")
            by_regime.setdefault(r, {"n": 0, "wins": 0, "pnl_sum": 0.0})
            by_regime[r]["n"]       += 1
            by_regime[r]["wins"]    += int(t.get("won", False))
            by_regime[r]["pnl_sum"] += float(t.get("pnl_usd", 0))

        breakdown = {}
        for regime, stats in by_regime.items():
            breakdown[regime] = {
                "n_trades": stats["n"],
                "win_rate": round(stats["wins"] / max(stats["n"],1) * 100, 1),
                "total_pnl": round(stats["pnl_sum"], 2),
                "avg_pnl_per_trade": round(stats["pnl_sum"] / max(stats["n"],1), 2),
            }

        if breakdown:
            best  = max(breakdown, key=lambda k: breakdown[k]["win_rate"])
            worst = min(breakdown, key=lambda k: breakdown[k]["win_rate"])
        else:
            best = worst = None

        return {
            "status": "complete", "total_trades": len(trades),
            "by_regime": breakdown,
            "best_regime": best, "worst_regime": worst,
            "recommendation": (
                f"Strongest in '{best}' regime, weakest in '{worst}' regime — "
                f"consider reducing size or disabling signals during '{worst}' conditions"
                if best and worst and best != worst else
                "Insufficient regime variation to make a recommendation"),
        }

    def print_regime_report(self, report: dict):
        print("\n" + "=" * 56)
        print("  STRATEGY REPLAY — REGIME PERFORMANCE BREAKDOWN")
        print("=" * 56)
        if report.get("status") != "complete":
            print(f"  {report.get('status')}")
            print("=" * 56 + "\n")
            return
        for regime, stats in report.get("by_regime", {}).items():
            print(f"  {regime:<10} n={stats['n_trades']:<4} WR={stats['win_rate']:>5.1f}%  "
                  f"total_pnl={stats['total_pnl']:>+9.2f}  avg/trade={stats['avg_pnl_per_trade']:>+7.2f}")
        print("-" * 56)
        print(f"  Best:  {report.get('best_regime')}")
        print(f"  Worst: {report.get('worst_regime')}")
        print(f"  {report.get('recommendation','')}")
        print("=" * 56 + "\n")

    def walk_forward(self, df: pd.DataFrame, pipeline_fn,
                     train_frac:float=0.7, n_windows:int=4,
                     initial_equity:float=10_000.0) -> List[BacktestResult]:
        results = []
        total   = len(df)
        step    = total//(n_windows+1)
        for w in range(n_windows):
            start = w*step; mid=start+int(step*train_frac); end=start+step+step//n_windows
            test_df = df.iloc[mid:min(end,total)]
            if len(test_df) < 300:
                continue
            r = self.run(test_df, pipeline_fn, initial_equity)
            r.walk_forward_results = [{"window":w,"start":start,"mid":mid,"end":min(end,total)}]
            results.append(r)
        return results

    def print_report(self, r: BacktestResult):
        print(f"\n{'═'*55}")
        print(f"  QUANTEX BACKTEST REPORT")
        print(f"{'═'*55}")
        print(f"  Trades:       {r.total_trades}  ({r.wins}W / {r.losses}L)")
        print(f"  Win rate:     {r.win_rate:.1f}%")
        print(f"  Total return: {r.total_return_pct:+.2f}%")
        print(f"  Max drawdown: {r.max_drawdown_pct:.2f}%")
        print(f"  Sharpe:       {r.sharpe_ratio:.2f}")
        print(f"  Sortino:      {r.sortino_ratio:.2f}")
        print(f"  Expectancy:   {r.expectancy_pct:+.3f}%")
        print(f"  Profit factor:{r.profit_factor:.2f}")
        print(f"  Degradation:  {r.degradation_score:.0f}/100")
        print(f"  Equity:       ${r.initial_equity:,.0f} → ${r.final_equity:,.0f}")
        print(f"{'═'*55}")


# ═══════════════════════════════════════════════════════════════════════
# §17  HEALTH MONITOR — preflight, watchdog, integrity check
# ═══════════════════════════════════════════════════════════════════════
REQUIRED_PKGS = ["numpy","pandas","ccxt","ta","xgboost","sklearn","joblib","requests"]

class HealthChecker:
    def check_packages(self) -> Dict[str,bool]:
        results = {}
        for pkg in REQUIRED_PKGS:
            import importlib
            try:
                importlib.import_module(pkg if pkg!="sklearn" else "sklearn")
                results[pkg]=True
            except ImportError:
                results[pkg]=False
        return results

    def check_folders(self) -> Dict[str,bool]:
        out={}
        for folder in ["brain_data","models","logs"]:
            os.makedirs(folder,exist_ok=True)
            out[folder]=True
        return out

    def check_runtime(self) -> Dict[str,bool]:
        return {
            "ccxt":       CCXT_OK,
            "ta_lib":     TA_OK,
            "xgboost":    XGB_OK,
            "sklearn":    SKLEARN_OK,
            "joblib":     JOBLIB_OK,
            "requests":   REQUESTS_OK,
        }

    def full_report(self) -> Tuple[bool, dict]:
        pkgs    = self.check_packages()
        folders = self.check_folders()
        runtime = self.check_runtime()
        core_ok = pkgs.get("numpy",False) and pkgs.get("pandas",False)
        return core_ok, {"packages":pkgs,"folders":folders,"runtime":runtime}

    def print_report(self, report:dict):
        rt = report.get("runtime",{})
        pk = report.get("packages",{})
        print(f"\n  {'─'*48}")
        print(f"  QUANTEX HEALTH CHECK")
        print(f"  {'─'*48}")
        print(f"  Runtime flags:")
        for k,v in rt.items():
            print(f"    {'✅' if v else '⚠️ '} {k}")
        missing = [k for k,v in pk.items() if not v]
        if missing:
            print(f"\n  ⚠️  Missing packages: {', '.join(missing)}")
            print(f"     pip install {' '.join(missing)}")
        else:
            print(f"\n  ✅ All required packages available")
        print(f"  {'─'*48}\n")


class WatchdogThread(threading.Thread):
    def __init__(self, timeout:int=360, alert_engine=None):
        super().__init__(daemon=True, name="quantex-watchdog")
        self.timeout  = timeout
        self.alerts   = alert_engine
        self._beat    = datetime.utcnow()
        self._run     = True
        self._warned  = False

    def heartbeat(self):
        self._beat   = datetime.utcnow()
        self._warned = False

    def stop(self): self._run = False

    def run(self):
        while self._run:
            time.sleep(30)
            if not self._run: break
            elapsed = (datetime.utcnow()-self._beat).total_seconds()
            if elapsed > self.timeout and not self._warned:
                msg = f"Watchdog: no heartbeat for {elapsed/60:.1f}m (limit {self.timeout/60:.0f}m)"
                log.critical(msg)
                self._warned = True
                if self.alerts:
                    try: self.alerts.send_emergency(msg)
                    except Exception as _load_exc:
                        log.warning(f"WatchdogThread: emergency alert delivery FAILED "
                                   f"({_load_exc}) -- the alert channel itself is not "
                                   f"working; this failure has no other visibility")


# ═══════════════════════════════════════════════════════════════════════
# §18  SIGNAL LOGGER — structured JSONL audit trail
# ═══════════════════════════════════════════════════════════════════════
class SignalLogger:
    def __init__(self, path:str="logs/signals.jsonl"):
        self.path = state_path(path)
        os.makedirs(os.path.dirname(os.path.abspath(self.path)) or "logs", exist_ok=True)

    def write(self, record:dict):
        record["logged_at"]=datetime.utcnow().isoformat()
        try:
            append_jsonl_bounded(self.path, record)
        except OSError: pass

    def last(self, n:int=5) -> list:
        try:
            with open(self.path,"r") as f: lines=f.readlines()
            return [json.loads(l) for l in lines[-n:] if l.strip()]
        except Exception: return []


# ═══════════════════════════════════════════════════════════════════════
# §19  MASTER ORCHESTRATOR — QuantexUltimate
# ═══════════════════════════════════════════════════════════════════════
class InsufficientTrainingDataError(RuntimeError):
    """
    RS-1.1 Phase 4. Raised by QuantexUltimate.startup() when there isn't
    enough historical data to train the initial model -- replaces a bare
    `sys.exit(1)` at that call site, whose only observable trace at the
    SymbolWorker/multi_symbol.py orchestration boundary was the exit code
    itself (`str(SystemExit(1)) == "1"`), not the actual reason.

    A plain Exception subclass, not BaseException -- SymbolWorker.startup()
    already catches `(Exception, SystemExit)` (RS-1 Task 1), so this is
    caught by the existing Exception half of that clause with no change
    needed there. The SystemExit half of that catch is left untouched and
    still guards against any other sys.exit() call this or a future
    version of startup() might raise -- this is a fix at the one known
    call site, not a removal of the safety net around unknown ones.
    """
    pass


class QuantexUltimate:
    """
    Single orchestrator — initialises all 11 components and runs the
    12-step trading pipeline every candle.

    Modes: live, demo, backtest, retrain, check, status, reset
    """
    VERSION = "1.0"

    def __init__(self, cfg: dict = None, port_guardian: "Optional[PortfolioExposureGuardian]" = None):
        self.cfg          = cfg or CONFIG
        self.running      = False
        self._restarts    = 0
        self._candles     = 0
        self._last_signal = "NONE"
        self._last_conf   = 0.0
        self._last_grade  = "—"
        self._last_alert  = "—"
        # Phase 4 (final remediation pass, BUG-006): when running under
        # MultiSymbolScanner, that scanner already builds ONE shared,
        # absolute-pathed PortfolioExposureGuardian and uses it
        # authoritatively in select_and_execute() to gate every trade
        # across every symbol BEFORE a worker is even invoked. Without
        # this injection point, __init__ unconditionally built a SECOND,
        # separate PortfolioExposureGuardian per worker (see further
        # down) that could only ever see its own symbol's own position
        # -- functionally near-inert for cross-symbol correctness, but
        # a genuine architectural hazard: two independently-persisted
        # ledgers of the same class, one authoritative and one
        # redundant, is exactly the kind of thing a future change could
        # accidentally make actually diverge. If a shared instance is
        # passed in (multi-symbol mode), it is used directly -- no
        # second instance is created. If None (standalone single-symbol
        # CLI, which has no scanner and therefore no shared instance to
        # inject), the original per-instance construction is preserved
        # unchanged, since that path's exposure check IS the only one
        # that will ever run for it.
        self._injected_port_guardian = port_guardian

        # Phase A components (initialised in startup())
        self.hmm_engine:        Optional[HMMRegimeEngine] = None
        self.meta_labeler:      Optional[MetaLabeler]     = None
        self._active_trade:     Optional[dict]            = None
        self._active_signal_id: Optional[str]             = None
        self._last_df:          Optional[pd.DataFrame]    = None

        # Phase B components (initialised in startup())
        self.wfv:        Optional[WalkForwardValidationEngine] = None
        self.ensemble:   Optional[EnsemblePredictionEngine]    = None
        self.dyn_risk:   Optional[DynamicRiskEngine]           = None
        self.quality:    Optional[TradeQualityScorer]          = None
        self.guardian:   Optional[DrawdownGuardian]            = None
        self.online:     Optional[OnlineLearningManager]       = None
        self.explainer:  Optional[ExplainabilityLayer]         = None
        self._last_quality_score:  float = 0.0
        self._last_ensemble_agree: float = 0.0
        self._last_guardian_locked:bool  = False

        # Phase C components (initialised in startup())
        self.regime_switcher: Optional[AdaptiveRegimeSwitcher]      = None
        self.exec_intel:      Optional[ExecutionIntelligenceEngine]  = None
        self.microstructure:  Optional[MicrostructureEngine]         = None
        self.bayes_sizer:     Optional[BayesianPositionSizer]        = None
        self.journal:         Optional[TradeJournalAI]               = None
        self.port_guardian:   Optional[PortfolioExposureGuardian]    = None
        self.mc_stress:       Optional[MonteCarloStressEngine]       = None
        self._last_exec_score:        float = 50.0
        self._last_regime_confidence: float = 0.0
        self._last_regime_votes:      dict  = {}
        self._last_journal_id:        Optional[str] = None

        # Phase D components (initialised in startup())
        self.data_integrity:  Optional[DataIntegrityEngine]            = None
        self.model_registry:  Optional[ModelRegistryManager]           = None
        self.shadow_val:      Optional[ShadowValidationEngine]         = None
        self.drift_engine:    Optional[MarketDriftEngine]              = None
        self.adaptive_weights:Optional[AdaptiveEnsembleWeightManager]  = None
        self.news_shield:     Optional[NewsEventShield]                = None
        self.cross_asset:     Optional[CrossAssetIntelligence]         = None
        self.micro_v2:        Optional[MicrostructureEngineV2]         = None  # alias; actual instance lives in self.microstructure
        self.analytics_dash:  Optional[InstitutionalAnalyticsDashboard]= None
        self._last_data_severity:   str   = "clean"
        self._last_drift_frozen:    bool  = False
        self._last_news_blocked:    bool  = False
        self._last_cross_asset_riskoff: bool = False
        self._shadow_trial_active:  bool  = False

        # Phase E components (initialised in startup())
        self.trade_db:        Optional[TradeDatabase]                 = None
        self.exec_sim:        Optional[ExecutionSimulator]             = None
        self.health_ctrl:     Optional[SystemHealthController]         = None
        self.experiment_tracker: Optional[ExperimentTracker]           = None
        self.readiness_gate:  Optional[ReadinessGate]                  = None
        self.pocketoption:    Optional[PocketOptionAnalyzer]           = None
        self.ai_review:       Optional[AIReviewAgent]                  = None
        self.broker:          Optional[BrokerAdapter]                  = None
        self._recent_outcomes: List[dict] = []   # rolling list for SystemHealthController

        # Phase E+ components (initialised in startup())
        self.session_analyzer: Optional[SessionAnalyzer]      = None
        self.ab_testing:       Optional[ABTestingEngine]       = None
        self.daily_scheduler:  Optional[DailyReportScheduler]  = None

        # Core components (initialised in startup())
        self.fetcher:    Optional[DataFetcher]      = None
        self.feat:       Optional[FeatureEngine]    = None
        self.regime:     Optional[RegimeEngine]     = None
        self.smc:        Optional[SMCEngine]        = None
        self.intel:      Optional[MarketIntelligence]= None
        self.mtf:        Optional[MTFAnalyzer]      = None
        self.model:      Optional[MetaModel]        = None
        self.gate:       Optional[ConsensusGate]    = None
        self.brain:      Optional[AdaptiveBrain]    = None
        self.risk:       Optional[RiskManager]      = None
        self.executor:   Optional[ExecutionEngine]  = None
        self.alerts:     Optional[AlertEngine]      = None
        self.backtester: Optional[Backtester]       = None
        self.health:     HealthChecker              = HealthChecker()
        self.sig_log:    SignalLogger               = SignalLogger()
        self.watchdog:   Optional[WatchdogThread]   = None
        self._state_dir: Optional[str]              = getattr(_STATE_DIR_LOCAL, "path", None)
        self._ACTIVE_TRADE_FILE                     = state_path("brain_data/active_trade.json")
        self._rejection_log_path                    = state_path("logs/execution_rejections.jsonl")
        self._trade_lock                            = threading.RLock()

        signal.signal(signal.SIGINT,  self._on_signal)
        signal.signal(signal.SIGTERM, self._on_signal)

    def _on_signal(self, sig, frame):
        log.info(f"Signal {sig} received — shutting down")
        self.running = False

    def startup(self):
        log.info("="*60)
        log.info("  QUANTEX ULTIMATE v" + self.VERSION + " — STARTING UP")
        log.info("="*60)
        # Health check
        ok, report = self.health.full_report()
        if not ok:
            self.health.print_report(report)
            sys.exit("Critical packages missing")
        self.health.print_report(report)
        # Initialise all components under this bot's state directory
        _sdir = getattr(self, "_state_dir", None) or getattr(_STATE_DIR_LOCAL, "path", None) or os.path.abspath(os.getcwd())
        with use_state_dir(_sdir):
            self.fetcher    = DataFetcher(self.cfg)
            self.feat       = FeatureEngine()
            self.regime     = RegimeEngine()
            self.smc        = SMCEngine()
            self.intel      = MarketIntelligence()
            self.mtf        = MTFAnalyzer(self.cfg)
            self.model      = MetaModel(self.cfg.get("model_dir","models"))
            self.gate       = ConsensusGate(
                smc_w=self.cfg["smc_weight"], ai_w=self.cfg["ai_weight"],
                mom_w=self.cfg["momentum_weight"],
                min_conf=self.cfg["min_confidence"],
                strong_conf=self.cfg["strong_confidence"])
            self.brain      = AdaptiveBrain()
            self.risk       = RiskManager(self.cfg)
            self.executor   = ExecutionEngine(self.cfg)
            self.alerts     = AlertEngine(self.cfg)
            self.backtester = Backtester(self.cfg)
            # Phase D: Foundation safety layer — initialised FIRST,
            # before any model training, since they protect everything downstream
            self.data_integrity = DataIntegrityEngine()
            self.model_registry = ModelRegistryManager(self.cfg.get("model_dir","models"))
            self.shadow_val      = ShadowValidationEngine()
            log.info("Phase D foundation layer initialised (DataIntegrity+ModelRegistry+Shadow)")

            # Phase A: HMM Regime Engine + Meta-Labeler
            self.hmm_engine   = HMMRegimeEngine(self.cfg.get("model_dir","models"))
            self.meta_labeler = MetaLabeler(self.cfg.get("model_dir","models"))

            # Phase C: 7 advanced engines (microstructure upgraded to V2 below)
            self.regime_switcher = AdaptiveRegimeSwitcher(self.cfg.get("model_dir","models"))
            self.exec_intel      = ExecutionIntelligenceEngine()
            self.microstructure  = MicrostructureEngineV2(self.fetcher if hasattr(self,"fetcher") else None)
            self.bayes_sizer     = BayesianPositionSizer()
            self.journal         = TradeJournalAI()
            self.port_guardian   = (self._injected_port_guardian
                                   if self._injected_port_guardian is not None
                                   else PortfolioExposureGuardian(self.cfg))
            self.mc_stress       = MonteCarloStressEngine()
            log.info("Phase C engines initialised (microstructure=V2)")

            # Phase D: core adaptive intelligence + context engines
            self.drift_engine     = MarketDriftEngine()
            self.adaptive_weights = AdaptiveEnsembleWeightManager()
            self.news_shield      = NewsEventShield()
            self.cross_asset      = CrossAssetIntelligence()
            self.analytics_dash   = InstitutionalAnalyticsDashboard()
            log.info("Phase D engines initialised (drift+weights+news+crossasset+analytics)")

            # Phase E: autonomous validation + paper trading layer
            self.trade_db          = TradeDatabase()
            self.exec_sim          = ExecutionSimulator(mode=self.cfg.get("execution_mode","normal"))
            self.health_ctrl       = SystemHealthController()
            self.experiment_tracker= ExperimentTracker()
            self.readiness_gate    = ReadinessGate()
            self.pocketoption      = PocketOptionAnalyzer()
            self.ai_review         = AIReviewAgent()
            self.broker            = BrokerAdapter(
                mode="paper" if self.cfg.get("dry_run", True) else "testnet",
                executor=self.executor if hasattr(self, "executor") else None)
            log.info("Phase E engines initialised (TradeDB+ExecSim+Health+Experiments+Readiness+PocketOption+AIReview+Broker)")

            # Phase E+: refinement layer
            self.session_analyzer = SessionAnalyzer()
            self.ab_testing       = ABTestingEngine()
            self.daily_scheduler  = DailyReportScheduler()
            log.info("Phase E+ engines initialised (SessionAnalyzer+ABTesting+DailyScheduler)")

        # Phase E+: periodic DB integrity check + backup rotation on startup
        if self.trade_db:
            integrity = self.trade_db.check_integrity()
            if integrity.get("status") == "ok":
                log.info("TradeDatabase integrity: OK")
            self.trade_db.backup_rotate(max_backups=5)

        # Phase B: 7 performance engines
        _sdir2 = getattr(self, "_state_dir", None) or getattr(_STATE_DIR_LOCAL, "path", None) or os.path.abspath(os.getcwd())
        with use_state_dir(_sdir2):
            self.wfv       = WalkForwardValidationEngine(
                n_windows        = self.cfg.get("wfv_windows",          4),
                train_frac       = self.cfg.get("wfv_train_frac",    0.70),
                reject_threshold = self.cfg.get("wfv_reject_threshold",0.15))
            self.ensemble  = EnsemblePredictionEngine(self.cfg.get("model_dir","models"))
            self.dyn_risk  = DynamicRiskEngine()
            self.quality   = TradeQualityScorer()
            self.guardian  = DrawdownGuardian(self.cfg)
            self.online    = OnlineLearningManager(self.cfg)
            self.explainer = ExplainabilityLayer()
        log.info("Phase B engines initialised ✅")

        # Load or train model
        self.model.load()
        _init_df = None
        # PRE-EXISTING BUG FIX (found via this session's first-ever real
        # second-startup test against a genuinely saved model -- every
        # prior session/audit only ever exercised the fresh-training
        # branch, since none had real exchange access to produce a
        # persisted model and then actually restart against it). Track
        # explicitly whether THIS call just trained a fresh model, since
        # `stats` (from self.model.train()) is only assigned in that
        # branch -- the registry-registration block below previously
        # gated on `self.model.trained`, which is also True on the
        # LOAD path, where `stats` was never assigned at all, raising
        # UnboundLocalError and crashing every restart against an
        # existing model. This also fixes a second, related problem:
        # without this flag, a loaded (not freshly trained) model would
        # get silently re-registered as a brand new "First version" in
        # ModelRegistry on every single restart, which is wrong
        # regardless of the crash.
        just_trained = False
        if not self.model.trained:
            log.info("No saved model — training from initial data...")
            _init_df = self._get_closed_data()
            if _init_df is not None and len(_init_df) >= self.cfg["min_candles"]:
                stats = self.model.train(_init_df, n_splits=self.cfg["train_splits"])
                just_trained = True
                self.model.save()
                log.info(f"Model trained: acc={stats['overall_accuracy']:.1%}")
            else:
                received = len(_init_df) if _init_df is not None else 0
                required = self.cfg["min_candles"]
                msg = f"Insufficient data for initial training: received {received} candles, required {required}"
                log.error(msg)
                raise InsufficientTrainingDataError(msg)
        else:
            log.info("Loading existing model + fetching data for HMM/Ensemble...")
            _init_df = self._get_closed_data()

        # Fit HMM + Ensemble on initial data
        if _init_df is not None:
            if self.hmm_engine.fit(_init_df):
                log.info("HMM Regime Engine fitted ✅")
            else:
                log.info("HMM using ADX fallback")
            if len(_init_df) >= 100:
                # RESTART-INTEGRITY FOLLOW-UP (small, safe, does not touch
                # predict()'s guard): if load() just successfully restored
                # fitted_features and correctly resynced feat_selector.
                # selected to match it (see MetaModel.load()), recomputing
                # here on _init_df -- a different data window than the one
                # the model was actually fit on -- would immediately
                # overwrite that correct resync with a fresh, likely
                # different, selection. predict()'s fitted_features check
                # would then safely reject the very first cycle (correct,
                # but needlessly so) rather than using the model that was
                # just proven consistent. Skip the recompute in exactly
                # that one case; every other case (fresh training, or a
                # load() that could not restore a consistent bundle)
                # still recomputes exactly as before.
                already_synced = (self.model.fitted_features and
                                   self.model.feat_selector.selected == self.model.fitted_features)
                if already_synced:
                    selected = self.model.feat_selector.selected
                    log.info(f"Feature selection: {len(selected)} features active "
                             f"(restored from disk, already consistent with the "
                             f"loaded model — not recomputed)")
                else:
                    selected = self.model.feat_selector.update(_init_df, FEATURE_COLS)
                    log.info(f"Feature selection: {len(selected)} features active")
            # Train ensemble
            ens_stats = self.ensemble.train(_init_df, FEATURE_COLS,
                                            n_splits=self.cfg.get("train_splits",5))
            log.info(f"Ensemble trained: {ens_stats}")
            # Phase C: train regime specialists
            spec_stats = self.regime_switcher.train_specialists(_init_df, FEATURE_COLS)
            log.info(f"Regime specialists: {spec_stats}")
            # Walk-forward validation on startup
            wfv_r = self.wfv.validate(_init_df, FEATURE_COLS)
            if not wfv_r.get("model_approved", False):
                log.warning(f"WFV: {wfv_r.get('recommendation')}")
            else:
                log.info(f"WFV: model approved ✅ degradation={wfv_r.get('degradation',0):.1%}")
            # Phase D: set MarketDrift baseline on initial data
            if self.drift_engine:
                self.drift_engine.set_baseline(_init_df, FEATURE_COLS)
                log.info("MarketDrift baseline established")
            # Phase D: register initial model in registry
            # STAGE V: previously registered with no performance metrics
            # at all (metadata only) -- now records the genuine,
            # held-out-evaluated accuracy from MetaModel.train()'s
            # Finding #2 fix, so future version comparisons in the
            # registry are actually comparing validated performance,
            # not just timestamps.
            if self.model_registry and just_trained:
                v_id = self.model_registry.register(
                    metrics={"trained_at": datetime.utcnow().isoformat(),
                             "n_features": len(self.model.fitted_features),
                             "n_candidate_features": len(FEATURE_COLS),
                             "fold_cv_accuracy": stats.get("overall_accuracy"),
                             "holdout_accuracy": stats.get("holdout_accuracy"),
                             "holdout_precision": stats.get("holdout_precision"),
                             "holdout_n": stats.get("holdout_n")},
                    notes="Initial startup training")
                self.model_registry.promote(v_id, "First version")
                self.model_registry.save_snapshot(v_id, self.model)  # Phase E+
                log.info(f"ModelRegistry: initial model registered as v{v_id} (snapshot saved)")

        # Watchdog
        self.watchdog = WatchdogThread(self.cfg["watchdog_timeout"], self.alerts)
        self.watchdog.start()
        # Startup notification
        execution_mode = "PAPER" if self.cfg.get("dry_run", True) else "EXCHANGE"
        data_mode = str(
            self.cfg.get(
                "market_data_mode",
                "testnet" if self.cfg.get("testnet") else "public",
            )
        ).upper()
        self.alerts.send_system(
            f"QUANTEX {self.VERSION} started | {self.cfg['asset']} {self.cfg['timeframe']} | "
            f"EXECUTION={execution_mode} MARKET_DATA={data_mode}",
            AlertLevel.MEDIUM)
        self._restore_active_trade()
        log.info("All components ready ✅")

    # ── Full data pipeline ────────────────────────────────────────────

    def _get_data(self, symbol:str=None, tf:str=None) -> Optional[pd.DataFrame]:
        s  = symbol or self.cfg["asset"]
        t  = tf     or self.cfg["timeframe"]
        df = self.fetcher.fetch(s, t, self.cfg["candle_limit"])
        if df is None: return None
        # Phase D: DataIntegrityEngine validates BEFORE any model sees data
        if self.data_integrity:
            try:
                result = self.data_integrity.validate(df, t)
                df     = result["clean_df"]
                self._last_data_severity = result["severity"]
                if result["severity"] == "critical":
                    log.error(f"DataIntegrity CRITICAL: {result['issues_found']} — skipping candle")
                    return None
                if result["severity"] == "major":
                    log.warning(f"DataIntegrity MAJOR: {result['issues_found']}")
            except Exception as exc:
                log.warning(f"DataIntegrity check error: {exc}")
        df = self.feat.build(df)
        if len(df) == 0 or getattr(self.feat, "last_latest_candle_dropped", False):
            log.error("_get_data: FeatureEngine dropped latest candle or produced empty frame — failing closed")
            return None
        df = self.regime.detect(df)
        df = self.smc.detect(df)
        return df

    def _get_closed_data(self) -> Optional[pd.DataFrame]:
        """_get_data() with the still-forming newest candle removed -- the
        same closed-candle test _CandleGate applies on the production
        SymbolWorker path (DataFetcher._drop_forming_mtf_candle reproduces
        its exact math). Used wherever data is consumed OUTSIDE the
        SymbolWorker (startup training frame and the offline CLI modes) so
        no path trains or evaluates on a candle that has not closed."""
        df = self._get_data()
        return self.fetcher._drop_forming_mtf_candle(df, self.cfg["timeframe"])

    def _run_pipeline(self, df: pd.DataFrame) -> dict:
        """Full pipeline A+B+C+D. Returns expert result dict."""
        if df is None or len(df) == 0 or getattr(getattr(self, "feat", None), "last_latest_candle_dropped", False):
            return {"final_signal": "HOLD", "trade_approved": False,
                    "confidence": 0.0, "grade": "—",
                    "override_reason": "Empty or stale feature frame",
                    "hmm_regime": "unknown", "regime": "caution"}

        # Phase D: News Event Shield — hard block FIRST
        if self.news_shield:
            try:
                news_r = self.news_shield.check()
                self._last_news_blocked = bool(news_r.get("blocked", True))
                if self._last_news_blocked:
                    log.info(f"NewsShield: {news_r.get('reason', 'blocked')}")
                    return {"final_signal": "HOLD", "trade_approved": False,
                            "confidence": 0.0, "grade": "—",
                            "override_reason": f"News: {news_r.get('reason', 'blocked')}",
                            "hmm_regime": "unknown", "regime": "caution"}
            except Exception as exc:
                log.warning(f"NewsShield error (failing closed): {exc}")
                self._last_news_blocked = True
                return {"final_signal": "HOLD", "trade_approved": False,
                        "confidence": 0.0, "grade": "—",
                        "override_reason": f"NewsShield failure: {exc}",
                        "hmm_regime": "unknown", "regime": "caution"}

        # Phase D: Market Drift freeze check
        if self.drift_engine and self.drift_engine.is_frozen():
            self._last_drift_frozen = True
            return {"final_signal": "HOLD", "trade_approved": False,
                    "confidence": 0.0, "grade": "—",
                    "override_reason": "MarketDrift frozen",
                    "hmm_regime": "unknown", "regime": "caution"}
        self._last_drift_frozen = False

        # Phase D: Cross-asset intelligence (cached 30min, no blocking)
        cross_result = {"risk_off": False, "bias_adjustment": 0.0, "notes": []}
        if self.cross_asset:
            try:
                cross_result = self.cross_asset.analyze()
                self._last_cross_asset_riskoff = cross_result.get("risk_off", False)
            except Exception as exc:
                log.warning(f"CrossAsset: {exc}")

        # Phase A Step 0: HMM regime prediction (before MTF — earliest signal)
        hmm_result = None
        if self.hmm_engine:
            try:
                hmm_result = self.hmm_engine.predict(df)
            except Exception as exc:
                log.warning(f"HMM predict: {exc}")

        # Phase C: 3-vote adaptive regime detection
        regime_result = {"regime": "trend", "votes": {},
                         "confidence": 50.0, "specialist_used": False,
                         "oos_accuracy": 0.0, "direction": 0, "probability": 0.5}
        if self.regime_switcher:
            try:
                regime_result = self.regime_switcher.predict(
                    df, FEATURE_COLS, hmm_result)
                rr = regime_result.get("regime_result", {})
                self._last_regime_confidence = rr.get("confidence", 50.0)
                self._last_regime_votes      = rr.get("votes", {})
            except Exception as exc:
                log.warning(f"AdaptiveRegimeSwitcher: {exc}")

        # Phase C: Microstructure analysis
        micro_result = {"microstructure_score": 50.0,
                        "micro_bias": 0, "micro_notes": []}
        if self.microstructure:
            try:
                micro_result = self.microstructure.analyze(df)
            except Exception as exc:
                log.warning(f"MicrostructureEngine: {exc}")

        # MTF
        mtf_data   = self.fetcher.fetch_mtf(
            self.cfg["asset"], self.cfg["timeframes_mtf"], limit=400)
        mtf_result = self.mtf.analyze(mtf_data)
        # External data
        funding    = self.fetcher.fetch_funding(self.cfg["asset"]) if self.cfg.get("use_futures") else None
        oi         = self.fetcher.fetch_oi(self.cfg["asset"])      if self.cfg.get("use_futures") else None
        intel_r    = self.intel.analyze(df, funding, oi)
        # Phase C: merge microstructure into intel
        intel_r["microstructure_score"] = micro_result.get("microstructure_score", 50.0)
        intel_r["micro_bias"]           = micro_result.get("micro_bias",           0)
        intel_r["micro_notes"]          = micro_result.get("micro_notes",          [])
        intel_r["cross_risk_off"]       = cross_result.get("risk_off",          False)
        intel_r["cross_bias_adj"]       = cross_result.get("bias_adjustment",   0.0)
        intel_r["cross_notes"]          = cross_result.get("notes",             [])
        # AI
        ai_dir, ai_prob, ai_conf = self.model.predict(df)
        # Dynamic weights
        regime  = str(df.iloc[-1].get("regime","unknown"))
        weights = self.brain.get_weights(regime)
        # Consensus (with HMM passed in — Phase A)
        eval_r = self.gate.evaluate(df, ai_dir, ai_prob, ai_conf,
                                     dyn_weights=weights,
                                     mtf_result=mtf_result,
                                     intel=intel_r,
                                     hmm_result=hmm_result)
        eval_r["direction"] = ai_dir
        # Expert brain
        expert = self.brain.analyze(df, eval_r, intel_r)
        expert["direction"]      = ai_dir
        expert["smc_score"]      = eval_r.get("smc_score",  0)
        expert["ai_score"]       = eval_r.get("ai_score",   0)
        expert["momentum_score"] = eval_r.get("momentum_score", 0)
        expert["regime"]         = regime
        expert["mtf"]            = mtf_result
        # STAGE V (Finding #6): AdaptiveRegimeSwitcher's specialist
        # direction/probability is NOT used for the live trading
        # decision (only regime_result's confidence/votes are, above) —
        # deliberately not wired in during Stage V, since doing so would
        # be new, unvalidated trading logic rather than a validation
        # fix. Surfaced explicitly here (not buried under the
        # underscore-prefixed _regime_result) so it is easy to find and
        # study against real outcomes later, as its own deliberate,
        # evidence-driven decision.
        expert["specialist_shadow_prediction"] = {
            "note": "NOT used in the live trading decision — logged for "
                    "future comparison against realized outcomes only.",
            "regime": regime_result.get("active_regime", regime),
            "specialist_used": regime_result.get("specialist_used", False),
            "direction": regime_result.get("direction", 0),
            "probability": regime_result.get("probability", 0.5),
            "oos_accuracy": regime_result.get("oos_accuracy", 0.0),
        }

        # Phase A: embed HMM info into expert result
        if hmm_result:
            expert["hmm_regime"]          = hmm_result.get("hmm_regime",          regime)
            expert["hmm_confidence"]      = hmm_result.get("hmm_confidence",        50.0)
            expert["hmm_transition_risk"] = hmm_result.get("hmm_transition_risk",   30.0)
            expert["hmm_available"]       = hmm_result.get("hmm_available",         False)

        # Phase A: Meta-labeler approval gate
        meta_r = {"approved": True, "meta_prob": 0.5, "active": False}
        if (self.meta_labeler and
                expert.get("final_signal") in ("BUY","SELL") and
                expert.get("trade_approved", False)):
            row    = df.iloc[-1].to_dict()
            meta_r = self.meta_labeler.approve(
                row,
                expert["final_signal"],
                float(expert.get("confidence", 0)),
                int(expert.get("direction", 0)),
                hmm_result)
            expert["meta_approved"] = meta_r.get("approved", True)
            expert["meta_prob"]     = meta_r.get("meta_prob", 0.5)
            expert["meta_active"]   = meta_r.get("active",    False)
            if meta_r.get("active") and not meta_r.get("approved"):
                expert["final_signal"]    = "HOLD"
                expert["trade_approved"]  = False
                expert["override_reason"] = meta_r.get(
                    "reason", "Meta-labeler: signal rejected")
                log.info(f"Meta-labeler override: {meta_r.get('reason')}")

        # ── Phase B Step 1: Ensemble prediction ──────────────────────
        ensemble_result = {"direction": 0, "probability": 0.5,
                           "confidence": 0.0, "agreement": 0.0,
                           "model_votes": {}, "ensemble_active": False}
        if self.ensemble and self.ensemble.trained:
            try:
                ensemble_result = self.ensemble.predict(df, FEATURE_COLS)
                expert["ensemble_direction"] = ensemble_result["direction"]
                expert["ensemble_prob"]      = ensemble_result["probability"]
                expert["ensemble_agreement"] = ensemble_result["agreement"]
                expert["ensemble_active"]    = ensemble_result["ensemble_active"]
                expert["model_votes"]        = ensemble_result["model_votes"]
                self._last_ensemble_agree    = ensemble_result["agreement"]
                # Override direction if ensemble disagrees strongly
                min_agree = float(self.cfg.get("min_model_agreement", 0.60))
                if (ensemble_result["ensemble_active"] and
                        ensemble_result["agreement"] < min_agree and
                        expert.get("final_signal") in ("BUY","SELL")):
                    expert["final_signal"]    = "HOLD"
                    expert["trade_approved"]  = False
                    expert["override_reason"] = (
                        f"Ensemble disagreement: "
                        f"{ensemble_result['agreement']:.0%} < {min_agree:.0%}")
                    log.info(f"Ensemble override: {expert['override_reason']}")
            except Exception as exc:
                log.warning(f"Ensemble predict: {exc}")

        # Phase D: cross-asset risk-off penalty on BUY confidence
        if cross_result.get("risk_off") and expert.get("final_signal") == "BUY":
            try:
                bias = float(cross_result.get("bias_adjustment", -10.0))
                old_c = float(expert.get("confidence", 0))
                new_c = max(0.0, old_c + bias)
                expert["confidence"] = new_c
                log.info(f"CrossAsset risk-off: conf {old_c:.1f}→{new_c:.1f}")
                min_c = float(self.cfg.get("min_confidence", 65))
                if new_c < min_c:
                    expert["final_signal"]   = "HOLD"
                    expert["trade_approved"] = False
                    expert["override_reason"] = f"CrossAsset risk-off {old_c:.1f}→{new_c:.1f}"
            except Exception as exc:
                log.warning(f"CrossAsset penalty: {exc}")

        # ── Phase B Step 2: Trade quality scoring ────────────────────
        # ── Phase B Step 2: Trade quality scoring ────────────────────
        quality_result = {"total_score": 0.0, "breakdown": {}, "explanation": "unscored"}
        if self.quality:
            try:
                quality_result = self.quality.score(
                    df, ensemble_result, meta_r, eval_r)
                q_score = quality_result.get("total_score")
                if not is_valid_finite_number(q_score):
                    raise ValueError(f"Non-finite quality score: {q_score}")
                expert["quality_score"]     = float(q_score)
                expert["quality_breakdown"] = quality_result.get("breakdown", {})
                self._last_quality_score    = float(q_score)
                # Quality gate
                threshold = float(self.cfg.get("trade_quality_threshold", 70))
                if (float(q_score) < threshold and
                        expert.get("final_signal") in ("BUY","SELL")):
                    expert["final_signal"]    = "HOLD"
                    expert["trade_approved"]  = False
                    expert["override_reason"] = (
                        f"Quality score {float(q_score):.0f} "
                        f"< threshold {threshold:.0f}")
                    log.info(f"Quality gate: {expert['override_reason']}")
            except Exception as exc:
                log.warning(f"Quality scorer error (failing closed): {exc}")
                if expert.get("final_signal") in ("BUY","SELL"):
                    expert["final_signal"]    = "HOLD"
                    expert["trade_approved"]  = False
                    expert["override_reason"] = f"Quality scorer failure: {exc}"

        # ── Phase B Step 3: Dynamic risk multiplier ──────────────────
        risk_mult = {"multiplier": 1.0, "factors": {},
                     "effective_risk_pct": 0, "rationale": "default"}
        if self.dyn_risk and self.risk:
            try:
                in_dd = (self.risk.account.peak_dd >
                         float(self.cfg.get("circuit_breaker", 15)) * 0.5)
                risk_mult = self.dyn_risk.compute_multiplier(
                    confidence         = float(expert.get("confidence", 0)),
                    ensemble_agreement = float(expert.get("ensemble_agreement", 0.5)),
                    regime             = regime,
                    in_drawdown        = in_dd or self.risk.account.in_recovery,
                    cfg                = self.cfg)
                expert["risk_multiplier"] = risk_mult["multiplier"]
                expert["risk_rationale"]  = risk_mult["rationale"]
            except Exception as exc:
                log.warning(f"DynamicRisk: {exc}")

        # Phase C: Execution Intelligence Gate
        exec_result = {"exec_score": 0.0, "size_factor": 0.0,
                       "approved": False, "breakdown": {}, "reason": "uninitialized"}
        if (self.exec_intel and
                expert.get("final_signal") in ("BUY","SELL") and
                expert.get("trade_approved", False)):
            try:
                exec_result = self.exec_intel.score(
                    df, expert["final_signal"],
                    int(expert.get("direction", 0)), self.cfg)
                self._last_exec_score = exec_result.get("exec_score", 0.0)
                if not exec_result.get("approved", False):
                    expert["final_signal"]    = "HOLD"
                    expert["trade_approved"]  = False
                    expert["override_reason"] = f"Execution: {exec_result.get('reason', 'unapproved')}"
                    log.info(f"ExecIntel blocked: {expert['override_reason']}")
                elif exec_result.get("size_factor", 1.0) < 1.0:
                    expert["exec_size_factor"] = exec_result["size_factor"]
                    log.info(f"ExecIntel: size {exec_result['size_factor']:.0%} — {exec_result.get('reason','')}")
            except Exception as exc:
                log.warning(f"ExecutionIntel error (failing closed): {exc}")
                expert["final_signal"]    = "HOLD"
                expert["trade_approved"]  = False
                expert["override_reason"] = f"ExecutionIntel failure: {exc}"

        # Phase C: Portfolio Exposure Check
        if (self.port_guardian and
                expert.get("final_signal") in ("BUY","SELL") and
                expert.get("trade_approved", False)):
            try:
                base_risk = float(self.cfg.get("risk_pct", 0.01)) * 100
                proposed  = base_risk * float(expert.get("risk_multiplier", 1.0))
                port_r    = self.port_guardian.check(self.cfg["asset"], proposed)
                if not port_r.get("allowed", False):
                    expert["final_signal"]    = "HOLD"
                    expert["trade_approved"]  = False
                    expert["override_reason"] = f"Portfolio: {port_r.get('reason', 'blocked')}"
                    log.info(f"PortfolioGuardian blocked: {expert['override_reason']}")
                elif port_r.get("adjusted_risk_pct", proposed) < proposed:
                    expert["port_size_adj"] = port_r["adjusted_risk_pct"]
                    log.info(f"Portfolio: {port_r.get('reason', '')}")
            except Exception as exc:
                log.warning(f"PortfolioGuardian error (failing closed): {exc}")
                expert["final_signal"]    = "HOLD"
                expert["trade_approved"]  = False
                expert["override_reason"] = f"PortfolioGuardian failure: {exc}"

        expert["_risk_mult"]       = risk_mult
        expert["_ensemble_result"] = ensemble_result
        expert["_quality_result"]  = quality_result
        expert["_exec_result"]     = exec_result
        expert["_regime_result"]   = regime_result
        expert["_micro_result"]    = micro_result
        expert["calibrated"]       = bool(
            self.model and self.model.calibrator.trained)

        # Phase E (E1): record EVERY signal — approved or rejected.
        # Rejected signals teach the system whether gates are filtering
        # correctly or too aggressively.
        if self.trade_db:
            try:
                sig_id = f"sig_{datetime.utcnow().strftime('%Y%m%d_%H%M%S_%f')}"
                self.trade_db.record_signal(
                    signal_id=sig_id, symbol=self.cfg["asset"],
                    signal=expert.get("final_signal", "HOLD"),
                    confidence=float(expert.get("confidence", 0)),
                    grade=expert.get("grade", "—"),
                    approved=bool(expert.get("trade_approved", False)),
                    rejection_reason=expert.get("override_reason", ""),
                    regime=expert.get("regime", "unknown"),
                    exec_score=float(self._last_exec_score),
                    quality_score=float(expert.get("quality_score", 0)))
                expert["_signal_db_id"] = sig_id
            except Exception as exc:
                log.warning(f"TradeDatabase record_signal: {exc}")

        return expert

    def _check_active_trade(self, df: pd.DataFrame):
        """Phase A: check if active trade hit SL/TP for meta-labeler outcome."""
        lock = getattr(self, "_trade_lock", None)
        if lock is None:
            lock = threading.RLock()
            self._trade_lock = lock
        with lock:
            self._check_active_trade_locked(df)

    def _check_active_trade_locked(self, df: pd.DataFrame):
        if self._active_trade is None or self._active_signal_id is None:
            return
        try:
            t = self._active_trade
            ex = self._resolve_exit(t, df)
            hit_sl = ex is not None and not ex["won"]
            hit_tp = ex is not None and ex["won"]
            if not (hit_sl or hit_tp):
                return

            # QX-01: idempotent close guard
            settled_ids = getattr(self, "_settled_trade_ids", None)
            if settled_ids is None:
                settled_ids = deque(maxlen=500)
                self._settled_trade_ids = settled_ids
            closed_sig_id = self._active_signal_id
            trade_key = t.get("id") or closed_sig_id
            if t.get("_settled") or (trade_key and trade_key in settled_ids):
                log.warning(f"Duplicate trade close blocked for {trade_key}")
                self._active_trade = None
                self._active_signal_id = None
                self._clear_active_trade_file()
                return
            t["_settled"] = True
            if trade_key:
                settled_ids.append(trade_key)

            won = bool(hit_tp)
            acct = self._settle_trade(t, ex)
            if (not is_valid_finite_number(acct.get("net_pnl"))
                    or not is_valid_finite_number(acct.get("fees"), positive_only=True)):
                log.critical(f"Invalid trade settlement calculation ({acct}); disarming and halting paper execution.")
                self._active_trade = None
                self._active_signal_id = None
                self._clear_active_trade_file()
                PAPER_HALT.activate("QuantexUltimate._check_active_trade", "Non-finite trade settlement")
                return

            # CRITICAL INVARIANT (QX-01): disarm active trade and remove active-trade
            # state BEFORE any risk accounting or downstream hook can raise.
            self._active_trade = None
            self._active_signal_id = None
            self._clear_active_trade_file()

            self._fees_paid_total    = getattr(self, "_fees_paid_total", 0.0) + acct["fees"]
            self._realized_pnl_total = getattr(self, "_realized_pnl_total", 0.0) + acct["net_pnl"]

            if getattr(self, "risk", None):
                try:
                    pnl = acct["net_pnl"]
                    self.risk.record_close(pnl, pnl > 0, self.cfg["asset"])
                except Exception as exc:
                    log.error(f"RiskManager record_close failed: {exc}")

            if getattr(self, "meta_labeler", None):
                try:
                    self.meta_labeler.record_outcome(closed_sig_id, won)
                except Exception as exc:
                    log.warning(f"MetaLabeler record_outcome: {exc}")

            if getattr(self, "guardian", None):
                try:
                    self.guardian.record_trade_result(won)
                except Exception as exc:
                    log.warning(f"DrawdownGuardian record_trade_result: {exc}")

            if getattr(self, "online", None):
                try:
                    self.online.record_trade(won)
                except Exception as exc:
                    log.warning(f"OnlineLearningManager record_trade: {exc}")

            if getattr(self, "bayes_sizer", None):
                try:
                    tp_d = abs(t["target"] - t["entry"]) / max(t["entry"], 1)
                    sl_d = abs(t["stop"]   - t["entry"]) / max(t["entry"], 1)
                    self.bayes_sizer.record_trade(
                        won,
                        win_pct  = tp_d * 100 if won  else 0.0,
                        loss_pct = sl_d * 100 if not won else 0.0)
                except Exception as exc:
                    log.warning(f"BayesianSizer record_trade: {exc}")

            if getattr(self, "journal", None) and getattr(self, "_last_journal_id", None):
                try:
                    self.journal.record_outcome(
                        self._last_journal_id, won,
                        pnl_pct = acct["net_pct"])
                except Exception as exc:
                    log.warning(f"TradeJournalAI record_outcome: {exc}")
                finally:
                    self._last_journal_id = None

            if getattr(self, "port_guardian", None):
                try:
                    self.port_guardian.remove_position(self.cfg["asset"])
                except Exception as exc:
                    log.warning(f"PortfolioExposureGuardian remove_position: {exc}")

            adaptive_w = getattr(self, "adaptive_weights", None)
            ensemble = getattr(self, "ensemble", None)
            if adaptive_w and ensemble:
                try:
                    for model_name in ensemble._models:
                        prob = float(ensemble._weights.get(model_name, 0.25))
                        adaptive_w.record_prediction(
                            model_name, prob,
                            1 if won else -1,
                            outcome=int(won),
                            pnl_pct=float(t.get("target",0)-t.get("entry",0)) /
                                    max(float(t.get("entry",1)),1) * 100 if won
                                    else float(t.get("stop",0)-t.get("entry",0)) /
                                         max(float(t.get("entry",1)),1) * 100)
                except Exception as exc:
                    log.warning(f"AdaptiveEnsembleWeightManager record_prediction: {exc}")

            shadow_v = getattr(self, "shadow_val", None)
            if shadow_v and getattr(shadow_v, "_shadow_active", False):
                try:
                    shadow_v.update_last_outcome(int(won))
                except Exception as exc:
                    log.warning(f"ShadowValidationEngine update_last_outcome: {exc}")

            drift_e = getattr(self, "drift_engine", None)
            last_df = getattr(self, "_last_df", None)
            if drift_e and last_df is not None:
                try:
                    drift_r = drift_e.check_drift(last_df, FEATURE_COLS)
                    if drift_r.get("should_freeze"):
                        log.warning("MarketDrift: freeze triggered after trade close")
                except Exception as exc:
                    log.warning(f"Drift check after trade: {exc}")

            exit_price = acct["exit_fill"]
            pnl_pct_e  = acct["net_pct"]
            net_won    = acct["net_pnl"] > 0
            if getattr(self, "trade_db", None):
                try:
                    self.trade_db.record_trade_close(
                        trade_id   = closed_sig_id,
                        exit_price = exit_price,
                        result     = "WIN" if net_won else "LOSS",
                        profit_loss_pct = pnl_pct_e,
                        exit_fee   = acct["exit_fee"],
                        gross_pnl  = acct["gross_pnl"],
                        net_pnl    = acct["net_pnl"],
                        exit_reason= acct["reason"],
                        exit_slippage_pct = acct["exit_slippage_pct"])
                except Exception as exc:
                    log.warning(f"TradeDatabase record_trade_close: {exc}")

            if getattr(self, "alerts", None):
                try:
                    self.alerts.send_trade_event(
                        "closed", self.cfg["asset"],
                        result="WIN" if net_won else "LOSS", pnl_pct=pnl_pct_e)
                except Exception as exc:
                    log.debug(f"send_trade_event closed: {exc}")

            recent = getattr(self, "_recent_outcomes", None)
            if recent is None:
                recent = []
                self._recent_outcomes = recent
            recent.append({"outcome": int(won), "pnl_pct": pnl_pct_e,
                           "ts": datetime.utcnow().isoformat()})
            if len(recent) > 200:
                self._recent_outcomes = recent[-200:]
            health_c = getattr(self, "health_ctrl", None)
            if health_c and len(self._recent_outcomes) % 5 == 0:
                try:
                    mdl = getattr(self, "model", None)
                    health_r = health_c.compute(
                        calibrator   = mdl.calibrator if mdl else None,
                        drift_engine = drift_e,
                        recent_trades= self._recent_outcomes)
                    if health_r.get("should_pause"):
                        log.warning(f"SystemHealth: {health_r['status']} "
                                   f"(score={health_r['health_score']})")
                        if health_r.get("emergency_alert"):
                            health_c.print_emergency_alert(health_r["emergency_alert"])
                            if getattr(self, "alerts", None):
                                self.alerts.send_emergency(
                                    health_r["emergency_alert"]["reason"],
                                    asset=self.cfg["asset"])
                except Exception as exc:
                    log.warning(f"SystemHealthController compute: {exc}")

            log.info(f"Trade closed: {acct['reason']} exit @ {exit_price:.4f} | "
                     f"gross={acct['gross_pnl']:+.2f} fees={acct['fees']:.2f} "
                     f"net={acct['net_pnl']:+.2f} USD ({pnl_pct_e:+.3f}%) | "
                     f"{'WIN' if net_won else 'LOSS'} | Phase A+B+C+D+E updated")
        except Exception as exc:
            log.warning(f"Active trade check: {exc}")

    # ── PAPER ACCOUNTING (release mandate #3) ─────────────────────────
    def _fee_rate(self) -> float:
        """Per-side taker fee as a fraction of notional (cfg bt_commission,
        the same setting the backtester uses)."""
        return max(0.0, float(self.cfg.get("bt_commission", 0.001)))

    def _exit_slippage(self) -> float:
        """Adverse slippage fraction applied to stop-loss fills (cfg
        bt_slippage, the same setting the backtester uses)."""
        return max(0.0, float(self.cfg.get("bt_slippage", 0.0005)))

    def _resolve_exit(self, t: dict, df: pd.DataFrame) -> Optional[dict]:
        """
        Decide whether the open paper position exited, using every CLOSED
        candle after the last one already examined (so a skipped scan
        cycle cannot hide a stop/target touch), in chronological order,
        FIRST TOUCH WINS. Within one candle where both levels were
        touched the order is unknowable from OHLC, so the STOP is assumed
        first (conservative -- never flatters the result).
        Stop fills use the worse of the stop and the candle open (gap
        through the stop) plus adverse slippage; take-profit fills at the
        limit price (no favourable-gap credit).
        """
        d      = int(t.get("direction", 1))
        stop   = float(t["stop"])
        target = float(t["target"])
        last_ts = t.get("last_checked_ts")
        try:
            rows = df[df.index > pd.Timestamp(last_ts)] if last_ts is not None else df.iloc[-1:]
        except Exception:
            rows = df.iloc[-1:]
        for ts, row in rows.iterrows():
            close = float(row["close"])
            o  = float(row.get("open", close))
            hi = float(row.get("high", close))
            lo = float(row.get("low",  close))
            hit_sl = (d == 1 and lo <= stop)   or (d == -1 and hi >= stop)
            hit_tp = (d == 1 and hi >= target) or (d == -1 and lo <= target)
            if hit_sl:
                base = min(o, stop) if d == 1 else max(o, stop)
                slip = self._exit_slippage()
                px   = base * (1.0 - slip) if d == 1 else base * (1.0 + slip)
                return {"won": False, "reason": "SL", "exit_price": px,
                        "slippage_pct": slip * 100.0, "ts": ts}
            if hit_tp:
                return {"won": True, "reason": "TP", "exit_price": target,
                        "slippage_pct": 0.0, "ts": ts}
        if len(rows) > 0:
            t["last_checked_ts"] = str(rows.index[-1])
        return None

    def _settle_trade(self, t: dict, ex: dict) -> dict:
        """Gross/net P&L from the actual simulated entry and exit fills."""
        raw_side = str(t.get("side", "BUY")).upper()
        default_dir = 1 if raw_side == "BUY" else -1
        d      = int(t.get("direction", default_dir))
        size   = float(t.get("size_units", t.get("size", 0.001)))
        entry  = float(t["entry"])
        exit_px = float(ex["exit_price"])
        fee    = self._fee_rate()
        gross  = (exit_px - entry) * size * d
        entry_fee = entry * size * fee
        exit_fee  = exit_px * size * fee
        net    = gross - entry_fee - exit_fee
        notional = max(entry * size, 1e-9)
        return {"exit_fill": exit_px, "gross_pnl": gross,
                "entry_fee": entry_fee, "exit_fee": exit_fee,
                "fees": entry_fee + exit_fee, "net_pnl": net,
                "net_pct": net / notional * 100.0,
                "reason": ex["reason"],
                "exit_slippage_pct": float(ex.get("slippage_pct", 0.0))}

    # ── Open-position persistence (restart safety) ────────────────────
    _ACTIVE_TRADE_FILE = "brain_data/active_trade.json"

    def _persist_active_trade(self) -> bool:
        """Write the open paper position atomically to disk with fsync and
        strict NaN rejection (QX-08)."""
        if self._active_trade is None:
            return True
        try:
            payload = {"trade": self._active_trade,
                       "asset": self.cfg["asset"],
                       "signal_id": self._active_signal_id,
                       "journal_id": getattr(self, "_last_journal_id", None),
                       "saved_at": datetime.utcnow().isoformat() + "Z"}
            atomic_write_json(self._ACTIVE_TRADE_FILE, payload, allow_nan=False)
            return True
        except Exception as exc:
            log.critical(f"Could not persist the open position ({exc}) -- halting paper execution.")
            PAPER_HALT.activate("QuantexUltimate._persist_active_trade",
                                f"Persistence failure: {exc}")
            return False

    def _clear_active_trade_file(self):
        try:
            if os.path.exists(self._ACTIVE_TRADE_FILE):
                os.remove(self._ACTIVE_TRADE_FILE)
        except OSError as exc:
            log.error(f"Could not remove the closed position's state file ({exc}); "
                      f"it may be wrongly restored on the next start.")

    def _restore_active_trade(self):
        """Restore an open paper position after a restart. A corrupt or
        implausible state file is quarantined (renamed) and reported at
        ERROR -- never silently trusted and never silently dropped."""
        path = self._ACTIVE_TRADE_FILE
        if not os.path.exists(path):
            return
        try:
            with open(path) as f:
                payload = json.load(f)
            t = payload["trade"]
            d = int(t["direction"])
            vals = [float(t[k]) for k in ("entry", "stop", "target", "size_units")]
            if d not in (1, -1) or not all(math.isfinite(v) and v > 0 for v in vals):
                raise ValueError(f"implausible position state: {t}")
            if not payload.get("signal_id"):
                raise ValueError("missing signal_id")
            if payload.get("asset") not in (None, self.cfg["asset"]):
                raise ValueError(f"state belongs to {payload.get('asset')}, "
                                 f"not {self.cfg['asset']}")
        except Exception as exc:
            bad = path + ".corrupt"
            try:
                os.replace(path, bad)
            except OSError:
                pass
            log.error(f"Persisted open-position state REJECTED ({exc}); quarantined "
                      f"as {bad}. The position it described is NOT being tracked -- "
                      f"check the trade journal database for an unclosed trade.")
            return
        self._active_trade     = t
        self._active_signal_id = payload["signal_id"]
        self._last_journal_id  = payload.get("journal_id")
        risk_pct_pct = float(t.get("risk_pct_pct", float(self.cfg.get("risk_pct", 0.01)) * 100))
        if self.risk:
            self.risk.record_open(self.cfg["asset"], risk_pct_pct)
        if self.port_guardian:
            self.port_guardian.add_position(self.cfg["asset"], risk_pct_pct, d)
        log.warning(f"Restored open paper position after restart: "
                    f"{'LONG' if d == 1 else 'SHORT'} {t['size_units']} @ {t['entry']} "
                    f"(stop {t['stop']}, target {t['target']}); stop/target checks "
                    f"resume from {t.get('last_checked_ts')}.")

    def reconcile_active_trade(self) -> dict:
        """Synchronize in-memory, on-disk, TradeDatabase, and PortfolioExposureGuardian state (QX-25)."""
        lock = getattr(self, "_trade_lock", None)
        if lock is None:
            lock = threading.RLock()
            self._trade_lock = lock
        with lock:
            issues = []
            asset = self.cfg.get("asset", "")
            # 1. Restore from disk if memory has no active trade but state file exists
            if self._active_trade is None and os.path.exists(self._ACTIVE_TRADE_FILE):
                self._restore_active_trade()
            # 2. Cross-check TradeDatabase open trades for this asset
            db_open = []
            if getattr(self, "trade_db", None):
                try:
                    all_trades = self.trade_db.get_trades(limit=500, closed_only=False)
                    db_open = [tr for tr in all_trades
                               if tr.get("symbol") == asset and not tr.get("time_close")]
                except Exception as exc:
                    issues.append(f"trade_db_check_error:{exc}")
            if self._active_trade is not None and not db_open:
                issues.append("in_memory_open_missing_from_trade_db")
            elif self._active_trade is None and db_open:
                issues.append(f"orphaned_open_trades_in_db:{len(db_open)}")
            # 3. Cross-check PortfolioExposureGuardian
            pg = getattr(self, "port_guardian", None)
            if pg is not None and hasattr(pg, "_positions"):
                has_pg = asset in pg._positions
                if (self._active_trade is not None) != has_pg:
                    issues.append(f"port_guardian_mismatch:mem={self._active_trade is not None},pg={has_pg}")
                    if self._active_trade is None and has_pg:
                        pg.remove_position(asset)
            return {
                "asset": asset,
                "active_in_memory": self._active_trade is not None,
                "active_signal_id": self._active_signal_id,
                "file_exists": os.path.exists(self._ACTIVE_TRADE_FILE),
                "db_open_count": len(db_open),
                "consistent": len(issues) == 0,
                "issues": issues,
            }

    def process_candle(self):
        self._candles += 1
        log.info(f"━━━ Candle #{self._candles} ━━━")
        # 1. Data -- CLOSED candles only (the still-forming newest candle is
        # dropped, exactly as on the SymbolWorker/_CandleGate path).
        df = self._get_closed_data()
        if df is None:
            log.error("Data pipeline failed — skipping candle")
            self.alerts.send_emergency("Data pipeline failure — candle skipped")
            return
        self._last_df = df                    # Phase A: store for _execute
        self._check_active_trade(df)          # Phase A: SL/TP outcome tracking

        # Phase B: DrawdownGuardian check BEFORE pipeline
        guardian_result = {"locked": False, "reason": "All clear", "locks_active": []}
        if self.guardian and self.risk:
            try:
                guardian_result = self.guardian.evaluate(
                    df,
                    self.risk.account.daily_pnl,
                    self.risk.account.weekly_pnl)
                self._last_guardian_locked = guardian_result["locked"]
                if guardian_result["locked"]:
                    log.warning(f"Guardian LOCKED: {guardian_result['reason']}")
                    self._dashboard_guardian(guardian_result)
                    return   # Skip entire pipeline — account protected
            except Exception as exc:
                log.warning(f"Guardian evaluate failed (failing closed): {exc}")
                self._last_guardian_locked = True
                return

        # 2-9. Full pipeline
        try:
            expert = self._run_pipeline(df)
        except Exception as exc:
            log.error(f"Pipeline error: {exc}", exc_info=True)
            expert = {"final_signal":"HOLD","direction":0,"confidence":0,
                      "grade":"C","trade_approved":False}
        # 10. Risk evaluation
        try:
            risk_r = self.risk.evaluate(df, expert, self.cfg["asset"])
        except Exception as exc:
            log.error(f"Risk manager error: {exc}")
            risk_r = RiskReport(trade_allowed=False, protection_reason=f"risk error:{exc}")
        # 11. Execution (if approved)
        if risk_r.trade_allowed and expert.get("final_signal") in ("BUY","SELL"):
            self._execute(expert, risk_r)
        # 12. Alerts
        try:
            self.alerts.send_signal(expert, risk_r, self.cfg["asset"])
        except Exception as exc:
            log.warning(f"Alert error: {exc}")
        # 13. Phase B: Online learning manager trigger
        if self.online and self.online.should_retrain():
            try:
                ol_result = self.online.run_retrain(
                    df, self.ensemble, self.model, self.wfv, FEATURE_COLS)
                log.info(f"OnlineLearning: {ol_result.get('status')}")
            except Exception as exc:
                log.warning(f"OnlineLearning retrain: {exc}")
        # Standard adaptive retrain (base model)
        try:
            self.model.update(df, self.cfg["retrain_interval"])
        except Exception as exc:
            log.warning(f"Retrain error: {exc}")

        # Phase D: shadow validation trial recording
        if self._shadow_trial_active and self.shadow_val and self.model:
            try:
                if self.shadow_val.is_trial_complete():
                    trial_result = self.shadow_val.evaluate()
                    self._shadow_trial_active = False
                    if trial_result["decision"] == "promote_shadow" and self.model_registry:
                        cur = self.model_registry.current_version()
                        if cur:
                            self.model_registry.promote(
                                cur["version_id"] + 1,
                                f"Shadow promoted: {trial_result['reason']}")
                    log.info(f"ShadowValidation: {trial_result['decision']} | {trial_result['reason']}")
                elif expert and self.shadow_val._shadow_active:
                    # Record this candle's predictions for trial scoring
                    shadow_dir   = int(expert.get("direction", 0))
                    shadow_prob  = float(expert.get("ensemble_prob", 0.5))
                    prod_dir     = int(expert.get("direction", 0))
                    prod_prob    = float(expert.get("ai_score", 50) / 100)
                    self.shadow_val.record_candle(shadow_dir, shadow_prob,
                                                   prod_dir, prod_prob)
            except Exception as exc:
                log.warning(f"Shadow trial recording: {exc}")

        # Phase D: adaptive ensemble weight check (weekly)
        if self.adaptive_weights and self.ensemble:
            try:
                if self.adaptive_weights.should_reweight():
                    aw_r = self.adaptive_weights.compute_weights(self.ensemble._weights)
                    if aw_r.get("status") == "reweighted":
                        self.ensemble._weights = aw_r["weights"]
                        log.info(f"AdaptiveWeights: reweighted {aw_r['weights']}")
            except Exception as exc:
                log.warning(f"AdaptiveWeights: {exc}")

        # Phase E+: daily report auto-generation (once per UTC day)
        if self.daily_scheduler and self.daily_scheduler.should_generate():
            try:
                daily_r = self.daily_scheduler.generate(
                    self.trade_db, self.journal, self.health_ctrl)
                self.daily_scheduler.print_report(daily_r)
            except Exception as exc:
                log.warning(f"DailyReportScheduler: {exc}")

        # Phase E+: periodic DB backup rotation (every 50 candles)
        if self.trade_db and self._candles % 50 == 0:
            try:
                self.trade_db.backup_rotate(max_backups=5)
            except Exception as exc:
                log.warning(f"TradeDatabase backup_rotate: {exc}")

        # Phase B: Record explanation for every decision
        if self.explainer:
            try:
                self.explainer.record(
                    candle         = self._candles,
                    symbol         = self.cfg["asset"],
                    expert         = expert,
                    ensemble_result= expert.get("_ensemble_result", {}),
                    quality        = expert.get("_quality_result",  {}),
                    risk_mult      = expert.get("_risk_mult",       {}),
                    guardian       = guardian_result,
                    final_approved = bool(risk_r.trade_allowed) if risk_r else False,
                    risk_report    = risk_r)
            except Exception as exc:
                log.warning(f"Explainability: {exc}")
        # 14. Log signal
        row = df.iloc[-1]
        self.sig_log.write({
            "candle": self._candles,
            "asset": self.cfg["asset"],
            "close": float(row.get("close",0)),
            "regime": str(row.get("regime","?")),
            "signal": expert.get("final_signal"),
            "grade":  expert.get("grade"),
            "conf":   expert.get("confidence"),
            "approved":    risk_r.trade_allowed,
            "risk_score":  risk_r.risk_score,
            "daily_pnl":   risk_r.daily_pnl_pct,
            # Phase A audit fields
            "hmm_regime":          expert.get("hmm_regime",          "—"),
            "hmm_confidence":      expert.get("hmm_confidence",        0),
            "hmm_transition_risk": expert.get("hmm_transition_risk",   0),
            "meta_approved":       expert.get("meta_approved",         True),
            "meta_prob":           expert.get("meta_prob",             0.5),
            "meta_active":         expert.get("meta_active",           False),
            "calibrated":          bool(self.model and self.model.calibrator.trained),
            "ic_features":         (len(self.model.feat_selector.selected)
                                    if self.model and self.model.feat_selector.selected
                                    else 0),
            # Phase B audit fields
            "quality_score":       expert.get("quality_score",       0),
            "ensemble_agreement":  expert.get("ensemble_agreement",  0),
            "ensemble_active":     expert.get("ensemble_active",     False),
            "risk_multiplier":     expert.get("risk_multiplier",     1.0),
            "wfv_approved":        bool(self.wfv and self.wfv.model_approved),
            "guardian_locked":     self._last_guardian_locked,
            # Phase C audit fields
            "active_regime_vote":  self._last_regime_votes,
            "regime_confidence":   self._last_regime_confidence,
            "exec_score":          self._last_exec_score,
            "explanation_id":      self._last_journal_id or "",
            # Phase D audit fields
            "drift_frozen":         self._last_drift_frozen,
            "news_blocked":         self._last_news_blocked,
            "cross_asset_risk_off": self._last_cross_asset_riskoff,
            "shadow_trial_active":  self._shadow_trial_active,
            "model_version":        (self.model_registry.status().get("current_version")
                                     if self.model_registry else None),
            # Phase E audit fields
            "signal_db_id":          expert.get("_signal_db_id", ""),
            "health_score":          (self.health_ctrl.status().get("latest_score")
                                       if self.health_ctrl else None),
            "execution_mode":        self.exec_sim.mode if self.exec_sim else "unknown",
            "broker_mode":           self.broker.mode if self.broker else "unknown",
        })
        # Update dashboard state
        self._last_signal = expert.get("final_signal","HOLD")
        self._last_conf   = float(expert.get("confidence",0))
        self._last_grade  = expert.get("grade","—")
        # Heartbeat
        if self.watchdog: self.watchdog.heartbeat()
        # Dashboard
        self._dashboard(df, expert, risk_r)

    def _execute(self, expert:dict, risk:RiskReport):
        lock = getattr(self, "_trade_lock", None)
        if lock is None:
            lock = threading.RLock()
            self._trade_lock = lock
        with lock:
            return self._execute_inner(expert, risk)

    def _execute_inner(self, expert:dict, risk:RiskReport):
        # RS-1.1 (post-Paper-Ready-Validated hotfix): refuse a second entry
        # while a position is already open, rather than silently
        # overwriting self._active_trade and orphaning the open position's
        # SL/TP tracking.
        if self._active_trade is not None:
            log.warning("_execute(): a position is already open — refusing a "
                        "second entry rather than silently overwriting "
                        "_active_trade and orphaning the open position's "
                        "SL/TP tracking.")
            return
        if not risk.trade_allowed: return
        sig = expert.get("final_signal")
        if sig not in ("BUY","SELL"): return
        side = "buy" if sig=="BUY" else "sell"

        # Phase B+C: apply Bayesian + dynamic + execution size multipliers
        mult      = float(expert.get("risk_multiplier",  1.0))
        exec_sf   = float(expert.get("exec_size_factor", 1.0))
        # Phase C: Bayesian sizer overrides dynamic risk if active
        if self.bayes_sizer and self.model and self.model.calibrator.trained:
            try:
                cal_prob = float(self.model.calibrator.calibrate(
                    float(expert.get("ensemble_prob", 0.5))))
                bayes_r  = self.bayes_sizer.compute(
                    calibrated_prob=cal_prob,
                    rr_ratio       =float(risk.risk_reward_ratio or self.cfg.get("rr_minimum",1.5)),
                    base_risk_pct  =float(self.cfg.get("risk_pct", 0.01)),
                    cfg            =self.cfg)
                mult = float(bayes_r["multiplier"])
                log.info(f"BayesianSizer: {bayes_r['rationale']}")
            except Exception as exc:
                log.warning(f"BayesianSizer in execute: {exc}")
        # Phase E+: session-aware size multiplier (reduces size during
        # historically weak sessions for this specific system)
        session_mult = 1.0
        if self.session_analyzer and self.trade_db:
            try:
                sess_report = self.session_analyzer.analyze(self.trade_db)
                session_mult = self.session_analyzer.session_size_multiplier(sess_report)
            except Exception as exc:
                log.debug(f"SessionAnalyzer: {exc}")

        # Apply all multipliers cleanly — never clamp <= 0 size to artificial floor (QX-04)
        units = float(risk.position_size_units) * mult * exec_sf * session_mult
        if not is_valid_finite_number(units, strictly_positive=True):
            self._reject_execution("invalid_size",
                                   f"Invalid computed position size: {units!r}",
                                   {"signal": sig, "intended_price": float(getattr(risk, "entry_price", 0) or 0),
                                    "units": units})
            return
        if mult < 1.0 or exec_sf < 1.0 or session_mult < 1.0:
            log.info(f"Size: base×{mult:.0%} exec×{exec_sf:.0%} session×{session_mult:.0%} "
                     f"= {units:.6f} units")

        # Phase E (E2): realistic execution simulation -- latency + slippage.
        # RC2 FAIL-CLOSED CONTRACT (audit F-02/F-03/F-04): a simulated entry is
        # accepted ONLY if the simulator produced a fill. Any failure here
        # skips the entry, records a structured rejection and changes NO
        # position, balance or journal -- it never falls back to the signal
        # price with zero costs.
        self.last_execution_rejection = None
        direction = 1 if sig == "BUY" else -1
        intended  = float(risk.entry_price)
        ctx = {"signal": sig, "intended_price": intended, "units": float(units),
               "stop_price": float(risk.stop_price), "target_price": float(risk.target_price)}
        if PAPER_HALT.halted:
            self._reject_execution("halted", PAPER_HALT.refusal_text(), ctx)
            return
        if not self.exec_sim:
            self._reject_execution("simulator_unavailable",
                                   "no ExecutionSimulator configured; refusing an ideal-price fill", ctx)
            return
        sim_fill_price = None
        sim_slippage   = 0.0
        try:
            atr_fraction = self._atr_fraction_for_simulation()
            ctx["atr_fraction"] = atr_fraction
            delayed = bool(self.cfg.get("simulate_entry_delay", False)
                           and self.exec_sim.get_latency() > 0)
            ctx["delayed"] = delayed
            future_price = None
            if delayed:
                future_price = self._observe_price_after_delay()
                ctx["observed_price"] = future_price
            fill = self.exec_sim.simulate_fill(
                intended_price=intended, direction=direction,
                atr_pct=atr_fraction, future_price=future_price, delayed=delayed)
            sim_fill_price = float(fill["fill_price"])
            sim_slippage   = float(fill["slippage_pct"])
            # validate the simulator's OUTPUT before anything is recorded: a
            # NaN/non-positive fill or a meaningless cost must never become a
            # position (fail closed at this boundary too)
            if not np.isfinite(sim_fill_price) or sim_fill_price <= 0:
                raise ExecutionSimulationError(f"simulator returned an invalid fill price {sim_fill_price!r}")
            if not np.isfinite(sim_slippage) or sim_slippage < 0:
                raise ExecutionSimulationError(f"simulator returned an invalid slippage figure {sim_slippage!r}")
            if delayed:
                # at the effective fill time the trade must still make sense:
                # a price already through the stop/target is not a fillable entry
                lo, hi = ((float(risk.stop_price), float(risk.target_price)) if direction == 1
                          else (float(risk.target_price), float(risk.stop_price)))
                if not (lo < sim_fill_price < hi):
                    raise ExecutionSimulationError(
                        f"delayed fill {sim_fill_price} is outside the stop/target bracket "
                        f"({lo}, {hi}); entry no longer valid at the effective fill time")
            if fill.get("price_change_pct_during_delay") is not None:
                log.info(f"ExecSim entry-delay: price moved "
                         f"{fill['price_change_pct_during_delay']:+.3f}% "
                         f"during the {fill['latency_sec']}s fill delay")
            if sim_slippage > 0.05:
                log.info(f"ExecSim [{fill['mode']}]: fill {sim_fill_price:.4f} "
                         f"vs intended {risk.entry_price:.4f} "
                         f"(slippage {sim_slippage:.3f}%, latency {fill['latency_sec']}s)")
        except Exception as exc:
            self._reject_execution("simulation", exc, ctx)
            return

        try:
            # Phase E (E8): route through BrokerAdapter when available
            if self.broker:
                result = self.broker.place_order(
                    self.cfg["asset"], side, units,
                    sim_fill_price, risk.stop_price, risk.target_price)
            else:
                result = self.executor.place_bracket(
                    self.cfg["asset"], side, units,
                    risk.entry_price, risk.stop_price, risk.target_price)
            if result.get("success"):
                log.info(f"EXECUTED: {sig} {units:.6f} @ {sim_fill_price:.2f}")
                self._last_alert = datetime.utcnow().strftime("%H:%M")

                # QX-07: Always create & record active trade + signal id unconditionally
                # even when meta_labeler or _last_df is unavailable.
                sig_id = f"SIG_{self.cfg.get('asset', 'UNK').replace('/', '_')}_{int(time.time()*1000)}_{uuid.uuid4().hex[:6]}"
                if getattr(self, "meta_labeler", None) and getattr(self, "_last_df", None) is not None:
                    try:
                        row = self._last_df.iloc[-1].to_dict()
                        rec_id = self.meta_labeler.record_signal(
                            row, sig,
                            float(expert.get("confidence", 0)),
                            int(expert.get("direction",    0)),
                            {"hmm_confidence":      expert.get("hmm_confidence",      50),
                             "hmm_transition_risk": expert.get("hmm_transition_risk", 30)})
                        if rec_id:
                            sig_id = str(rec_id)
                        log.info(f"Meta-labeler signal recorded: {sig_id}")
                    except Exception as exc:
                        log.warning(f"MetaLabeler record_signal failed (using fallback id {sig_id}): {exc}")

                entry_ts = (str(self._last_df.index[-1])
                            if getattr(self, "_last_df", None) is not None and len(self._last_df) > 0
                            else datetime.utcnow().isoformat())
                self._active_signal_id = sig_id
                self._active_trade = {
                    "id":         sig_id,
                    "symbol":     self.cfg["asset"],
                    "direction":  1 if sig == "BUY" else -1,
                    "side":       sig,
                    "entry":      float(sim_fill_price),
                    "stop":       float(risk.stop_price),
                    "target":     float(risk.target_price),
                    "size_units": float(units),
                    "entry_ts":        entry_ts,
                    "last_checked_ts": entry_ts,
                    "entry_fee":       float(sim_fill_price) * float(units) * self._fee_rate(),
                    "risk_pct_pct":    float(self.cfg.get("risk_pct", 0.01)) * mult * 100,
                }

                # Phase C: add to portfolio guardian tracking
                if getattr(self, "port_guardian", None):
                    try:
                        self.port_guardian.add_position(
                            self.cfg["asset"],
                            float(self.cfg.get("risk_pct", 0.01)) * mult * 100,
                            1 if sig == "BUY" else -1)
                    except Exception as exc:
                        log.error(f"PortfolioExposureGuardian add_position failed: {exc}")

                if getattr(self, "risk", None):
                    try:
                        self.risk.record_open(
                            self.cfg["asset"],
                            float(self.cfg.get("risk_pct", 0.01)) * mult * 100)
                    except Exception as exc:
                        log.error(f"RiskManager record_open failed: {exc}")

                # Phase C: record in trade journal
                if getattr(self, "journal", None) and getattr(self, "_last_df", None) is not None:
                    try:
                        row_j = self._last_df.iloc[-1].to_dict()
                        self._last_journal_id = self.journal.record(
                            trade_id       = sig_id,
                            expert         = expert,
                            df_row         = row_j,
                            exec_result    = expert.get("_exec_result",   {}),
                            quality_result = expert.get("_quality_result",{}),
                            regime_result  = expert.get("_regime_result", {}))
                    except Exception as exc:
                        log.warning(f"TradeJournalAI record failed: {exc}")

                # Phase E (E1): record trade_open in the consolidated database
                if getattr(self, "trade_db", None):
                    try:
                        db_ok = self.trade_db.record_trade_open(
                            trade_id        = sig_id,
                            symbol          = self.cfg["asset"],
                            direction       = 1 if sig == "BUY" else -1,
                            entry_price     = sim_fill_price,
                            confidence      = float(expert.get("confidence", 0)),
                            regime          = expert.get("regime", "unknown"),
                            strategy_version= str(
                                self.model_registry.status().get("current_version", "?")
                                if getattr(self, "model_registry", None) else "?"),
                            risk_score      = float(getattr(risk, "risk_score", 0)),
                            execution_mode  = self.exec_sim.mode if self.exec_sim else "unknown",
                            slippage_pct    = sim_slippage,
                            size_units      = float(units),
                            stop_price      = float(risk.stop_price),
                            target_price    = float(risk.target_price),
                            entry_fee       = float(sim_fill_price) * float(units) * self._fee_rate())
                        if db_ok is False:
                            log.error(f"TradeDatabase refused trade_open for {sig_id}")
                    except Exception as exc:
                        log.warning(f"TradeDatabase record_trade_open: {exc}")

                if self._persist_active_trade() is False:
                    log.critical("Critical state persistence failure in _execute; paper execution halted.")
                    return

                # Phase E+: trade-opened notification
                if getattr(self, "alerts", None):
                    try:
                        self.alerts.send_trade_event(
                            "opened", self.cfg["asset"],
                            direction=1 if sig == "BUY" else -1,
                            confidence=float(expert.get("confidence", 0)),
                            risk_pct=float(self.cfg.get("risk_pct", 0.01)) * mult * 100)
                    except Exception as exc:
                        log.debug(f"send_trade_event opened: {exc}")
            else:
                log.warning(f"Execution failed: {result.get('error','?')}")
                self._reject_execution("broker_refused", result.get("error", "?"), ctx)
        except Exception as exc:
            log.error(f"Execution error: {exc}")

    def _atr_fraction_for_simulation(self) -> float:
        """ATR as a FRACTION of price (atr14/close, the feature-frame column
        `atr_pct`) for the slippage model -- NOT the unitless atr_ratio."""
        df = self._last_df
        if df is None or len(df) == 0:
            raise ExecutionSimulationError("no feature row available for the volatility input")
        v = df.iloc[-1].get("atr_pct")
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise ExecutionSimulationError(f"atr_pct={v!r} is not numeric")
        if not np.isfinite(v) or not (0.0 <= v <= 1.0):
            raise ExecutionSimulationError(f"atr_pct={v!r} invalid (expected ATR/close as a fraction in [0, 1])")
        return v

    def _observe_price_after_delay(self) -> float:
        """Wait out the simulated latency, then take ONE fresh read-only price
        observation. Raises ExecutionSimulationError if no valid observation
        exists (shutdown, no capable data source, fetch failure, stale)."""
        delay = float(self.exec_sim.get_latency())
        if delay > 0 and SHUTDOWN_EVENT.wait(delay):
            raise ExecutionSimulationError("shutdown requested during the simulated entry delay")
        observe = getattr(self.fetcher, "fetch_latest_observation", None) if self.fetcher is not None else None
        if not callable(observe):
            raise ExecutionSimulationError("the data source cannot supply a post-delay price observation")
        try:
            obs = observe(self.cfg["asset"], self.cfg["timeframe"])
            price = float(obs["price"])
            obs_ts = pd.Timestamp(obs["candle_ts"])
        except Exception as exc:
            raise ExecutionSimulationError(f"post-delay price observation failed: {type(exc).__name__}: {exc}")
        if not np.isfinite(price) or price <= 0:
            raise ExecutionSimulationError(f"post-delay price {price!r} is invalid")
        sig_ts = pd.Timestamp(self._last_df.index[-1])
        if sig_ts.tzinfo is not None: sig_ts = sig_ts.tz_convert("UTC").tz_localize(None)
        if obs_ts.tzinfo is not None: obs_ts = obs_ts.tz_convert("UTC").tz_localize(None)
        if obs_ts < sig_ts:
            raise ExecutionSimulationError(
                f"post-delay observation candle {obs_ts} is older than the signal candle {sig_ts} (stale data)")
        return price

    def _reject_execution(self, stage: str, error, context: Optional[dict] = None):
        """Structured, observable record of a skipped simulated entry."""
        rec = {"ts": datetime.utcnow().isoformat(), "event": "execution_rejected",
               "reason": "execution_simulation_failed" if stage in ("simulation", "simulator_unavailable") else stage,
               "stage": stage,
               "error_type": type(error).__name__ if isinstance(error, BaseException) else "Rejection",
               "error": str(error), "symbol": self.cfg.get("asset"),
               "timeframe": self.cfg.get("timeframe"),
               "execution_mode": getattr(self.exec_sim, "mode", None),
               **(context or {})}
        self.last_execution_rejection = rec
        self.execution_rejections_total = getattr(self, "execution_rejections_total", 0) + 1
        log.error(f"EXECUTION REJECTED (fail-closed, no fill, no position change) | "
                  f"stage={stage} | {rec['error_type']}: {rec['error']} | "
                  f"{self.cfg.get('asset')} {context or ''}")
        try:
            rej_path = getattr(self, "_rejection_log_path", None) or state_path(os.path.join("logs", "execution_rejections.jsonl"))
            append_jsonl_bounded(rej_path, rec)
        except OSError as exc:
            log.warning(f"could not persist execution rejection: {exc}")

    def _dashboard(self, df:pd.DataFrame, expert:dict, risk:RiskReport):
        now   = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")
        row   = df.iloc[-1]
        price = float(row.get("close",0))
        reg   = str(row.get("regime","?")).upper()
        rsi   = float(row.get("rsi",50))
        adx   = float(row.get("adx",0))
        sig   = expert.get("final_signal","—")
        conf  = expert.get("confidence",0)
        grade = expert.get("grade","—")
        rsts  = self.risk.status() if self.risk else {}
        wr    = rsts.get("win_rate","—")
        eq    = rsts.get("equity","—")
        tt    = rsts.get("trades",0)
        rs    = rsts.get("state","—")
        dpnl  = risk.daily_pnl_pct
        mem   = len(self.brain.memory.memories) if self.brain else 0
        fg    = expert.get("fear_greed",50)
        tr    = expert.get("transition_risk",0)
        secs  = self._next_candle_secs()
        m, s  = divmod(int(secs), 60)
        cnt   = f"{m}m {s:02d}s"
        mode  = "DRY-RUN" if self.cfg.get("dry_run") else ("TESTNET" if self.cfg.get("testnet") else "LIVE")
        print(f"\n╔{'═'*54}╗")
        print(f"║{'QUANTEX ULTIMATE '+self.VERSION+' — '+mode:^54}║")
        print(f"╠{'═'*54}╣")
        print(f"║  {now:<52}║")
        print(f"║  {self.cfg['asset']:<10}  ${price:>12,.2f}  RSI:{rsi:>5.1f}  ADX:{adx:>5.1f}  ║")
        print(f"╠{'═'*54}╣")
        print(f"║  Signal: {sig:<8}  Conf: {conf:>5.1f}%  Grade: {grade:<6}        ║")
        print(f"║  Regime: {reg:<12}  F/G: {fg:>5.1f}  Trans: {tr:>4.0f}%       ║")
        print(f"╠{'═'*54}╣")
        print(f"║  Risk state: {rs:<10}  Daily P&L: {dpnl:>+6.2f}%              ║")
        print(f"║  Equity: {eq:<14}  Trades: {tt:<6}  WR: {wr:<8}   ║")
        print(f"║  Memories: {mem:<6}  Alert: {self._last_alert:<8}  Candle in: {cnt:<7}║")
        print(f"╠{'═'*54}╣")
        # Phase B rows
        qs_d  = self._last_quality_score
        ea_d  = self._last_ensemble_agree
        gd_d  = "LOCK" if self._last_guardian_locked else "OK"
        wfv_d = "OK" if (self.wfv and self.wfv.model_approved) else "WARN"
        ol_d  = self.online.status() if self.online else {}
        ol_t  = ol_d.get("trades_since_retrain", 0)
        rm_d  = expert.get("risk_multiplier", 1.0)
        print(f"║  QScore:{qs_d:>4.0f}  EnsAgree:{ea_d:>3.0%}  Guard:{gd_d:<5} WFV:{wfv_d:<5}   ║")
        print(f"║  RiskMult:{rm_d:>4.0%}  OL:{ol_t} trades  Phase B+C ACTIVE          ║")
        print(f"╠{'═'*54}╣")
        # Phase C row
        reg_d   = expert.get("_regime_result",{}).get("active_regime","trend").upper()[:8]
        regc_d  = self._last_regime_confidence
        exsc_d  = self._last_exec_score
        micro_d = expert.get("_micro_result",{}).get("microstructure_score",50.0)
        bwr_d   = self.bayes_sizer.status().get("posterior_win_rate","—") if self.bayes_sizer else "—"
        print(f"║  Regime:{reg_d:<9} Vote:{regc_d:>4.0f}%  ExecQ:{exsc_d:>4.0f}  Micro:{micro_d:>4.0f}  ║")
        print(f"║  BayesWR:{bwr_d:<8}  Journal:{'OK' if self.journal else '—':<4}              ║")
        print(f"╠{'═'*54}╣")
        # Phase D row
        drift_d  = "FROZEN" if self._last_drift_frozen else "OK"
        news_d   = "BLOCKED" if self._last_news_blocked else "OK"
        cross_d  = "RISK-OFF" if self._last_cross_asset_riskoff else "normal"
        shadow_d = "TRIAL" if self._shadow_trial_active else "—"
        mv_st    = self.model_registry.status() if self.model_registry else {}
        mv_id    = mv_st.get("current_version", "—")
        print(f"║  Drift:{drift_d:<7} News:{news_d:<8} Cross:{cross_d:<9}        ║")
        print(f"║  Shadow:{shadow_d:<6}  ModelV:{mv_id}  Phase D ACTIVE              ║")
        print(f"╠{'═'*54}╣")
        # Phase E row
        db_n      = self.trade_db.get_stats().get("total_trades_closed",0) if self.trade_db else 0
        health_sc = self.health_ctrl.status().get("latest_score","—") if self.health_ctrl else "—"
        es_mode   = self.exec_sim.mode.upper()[:4] if self.exec_sim else "—"
        br_mode   = self.broker.mode.upper()[:4] if self.broker else "—"
        print(f"║  DB:{db_n:<5}trades  Health:{health_sc}  ExecSim:{es_mode}  Broker:{br_mode} ║")
        print(f"║  Phase E ACTIVE — run --readiness for testnet verdict       ║")
        print(f"╚{'═'*54}╝")

    def _dashboard_guardian(self, guardian_result: dict):
        """Phase B: Display guardian lock when trading halted."""
        sep = "=" * 54
        print("\n" + sep)
        print("  GUARDIAN LOCKED -- TRADING HALTED")
        print(sep)
        for lock in guardian_result.get("locks_active", []):
            print("  WARNING: " + str(lock))
        print("  Trading resumes when all locks clear")
        print(sep + "\n")

    def _next_candle_secs(self) -> float:
        # RS-1.1 Phase 6: was an inline literal missing "1d" (fell back to
        # 60 min instead of 1440 for daily timeframe -- the confirmed bug).
        # Now derived from the canonical TIMEFRAME_SECONDS; identical
        # values for all 6 previously-supported keys, "1d" now correct.
        tf_m = TIMEFRAME_SECONDS.get(self.cfg["timeframe"], 3600) // 60
        now  = datetime.utcnow()
        used = (now.hour*60+now.minute) % tf_m
        rem  = tf_m - used
        tgt  = now + timedelta(minutes=rem)
        tgt  = tgt.replace(second=self.cfg.get("sleep_buffer_sec",10), microsecond=0)
        return max((tgt-now).total_seconds(), 10)

    def run(self):
        # Refuse BEFORE touching any state: see LegacyLoopUnsupportedError.
        raise LegacyLoopUnsupportedError(
            "The legacy single-symbol live loop (python quantex_engine.py with no "
            "mode flag) is not supported in this release: it has no closed-candle "
            "gate and could evaluate a candle that is still forming. Run the paper "
            "scanner instead:  .venv\\Scripts\\python.exe app.py  (then open "
            "http://127.0.0.1:5000).")
        self.running = True
        max_r = self.cfg["max_restarts"]
        log.info("Live loop started")
        while self.running and self._restarts <= max_r:
            try:
                self.process_candle()
            except KeyboardInterrupt:
                break
            except Exception as exc:
                self._restarts += 1
                log.critical(f"Loop crash #{self._restarts}: {exc}", exc_info=True)
                if self._restarts > max_r:
                    self.alerts.send_emergency(f"Max restarts reached — stopping")
                    break
                time.sleep(30)
            if not self.running: break
            secs = self._next_candle_secs()
            log.info(f"Next candle in {secs:.0f}s")
            elapsed = 0.0
            while elapsed < secs and self.running:
                time.sleep(min(5.0, secs-elapsed)); elapsed += 5.0
        self.shutdown()

    def run_demo(self):
        log.info("DEMO MODE — one cycle, no execution, no alerts")
        # Suppress execution and alerts
        orig_dry   = self.cfg["dry_run"]
        orig_tg    = self.cfg["telegram_token"]
        self.cfg["telegram_token"] = ""
        df = self._get_closed_data()
        if df is None:
            print("Demo failed: no data"); return
        expert = self._run_pipeline(df)
        risk_r = self.risk.evaluate(df, expert, self.cfg["asset"])
        self._dashboard(df, expert, risk_r)
        print(f"\n  Expert result: {json.dumps({k:v for k,v in expert.items() if k not in ('mtf',)}, indent=2, default=str)}")
        self.cfg["dry_run"]         = orig_dry
        self.cfg["telegram_token"]  = orig_tg

    def run_backtest(self):
        log.info("BACKTESTING MODE")
        df = self._get_closed_data()
        if df is None:
            print("Backtest failed: no data"); return
        def _pipeline(slice_df):
            try:
                d = self.feat.build(slice_df)
                d = self.regime.detect(d)
                d = self.smc.detect(d)
                ai_d,_,ai_c = self.model.predict(d)
                w  = self.brain.get_weights(str(d.iloc[-1].get("regime","")))
                er = self.gate.evaluate(d, ai_d, _, ai_c, dyn_weights=w)
                ex = self.brain.analyze(d, er)
                ex["direction"]=ai_d
                rr = self.risk.evaluate(d, ex, self.cfg["asset"])
                return {"signal":ex.get("final_signal","HOLD"),
                        "direction":ex.get("direction",0),
                        "stop_price":rr.stop_price,
                        "target_price":rr.target_price,
                        "confidence":ex.get("confidence",0)}
            except Exception:
                return {"signal":"HOLD","direction":0,"stop_price":0,"target_price":0,"confidence":0}
        result = self.backtester.run(df, _pipeline, self.cfg.get("bt_equity",10_000))
        self.backtester.print_report(result)
        # Walk-forward
        print("\n  Running walk-forward validation...")
        wf_results = self.backtester.walk_forward(df, _pipeline, n_windows=3)
        for i,r in enumerate(wf_results,1):
            print(f"  Window {i}: WR={r.win_rate:.1f}% | Return={r.total_return_pct:+.2f}% "
                  f"| DD={r.max_drawdown_pct:.2f}% | Sharpe={r.sharpe_ratio:.2f}")

    def run_retrain(self):
        log.info("FORCE RETRAIN — Phase A components included")
        df = self._get_closed_data()
        if df is None:
            print("Retrain failed: no data"); return
        # Phase A: refit HMM
        if self.hmm_engine:
            ok = self.hmm_engine.fit(df)
            print("  HMM Regime Engine:  " + ("OK refitted" if ok else "fallback mode"))
        # Retrain AI (OOS calibration inside train()). Feature selection is
        # recomputed inside train() on the pre-holdout slice only; a separate
        # pre-call on the FULL frame here was redundant (its result was
        # always overwritten) and would have looked at holdout rows.
        stats = self.model.train(df, n_splits=self.cfg["train_splits"])
        self.model.save()
        if self.model and self.model.feat_selector:
            print("  Feature selector:   " + str(len(self.model.fitted_features)) + "/" + str(len(FEATURE_COLS)) + " active")
        print("  Fold CV accuracy:   " + "{:.1%}".format(stats["overall_accuracy"]))
        print("  Fold CV precision:  " + "{:.1%}".format(stats["overall_precision"]))
        if stats.get("holdout_accuracy") is not None:
            print("  HOLDOUT accuracy:   " + "{:.1%}".format(stats["holdout_accuracy"]) +
                  "  (never-seen-during-training data, n={})".format(stats.get("holdout_n", 0)))
        else:
            print("  HOLDOUT accuracy:   n/a (dataset too small for a held-out split)")
        cal_ok = bool(self.model.calibrator and self.model.calibrator.trained)
        print("  Calibrator:         " + ("OK fitted" if cal_ok else "building OOS data"))
        print("  Features used:      " + str(len(self.model.feat_selector.selected)
                                              if self.model.feat_selector.selected
                                              else len(FEATURE_COLS)))
        if self.meta_labeler:
            ms = self.meta_labeler.status()
            print("  Meta-labeler:       " + str(ms["labeled_trades"]) + "/" + str(ms["min_required"]) +
                  " (" + ("ACTIVE" if ms["active"] else "building") + ")")

        # Phase D: register new model version in registry
        if self.model_registry:
            v_id = self.model_registry.register(
                metrics={"overall_accuracy": stats.get("overall_accuracy", 0),
                         "calibrator_fitted": stats.get("calibrator_fitted", False),
                         "trained_at": datetime.utcnow().isoformat()},
                notes="Periodic retrain via run_retrain()")
            self.model_registry.save_snapshot(v_id, self.model)  # Phase E+
            print("  ModelRegistry:      registered v" + str(v_id) + " (snapshot saved)")

        # Phase D: start shadow validation trial for new model
        if self.shadow_val:
            self.shadow_val.start_trial(shadow_model_ref=self.model)
            self._shadow_trial_active = True
            print("  ShadowValidation:   trial started (" +
                  str(self.shadow_val.TRIAL_CANDLES) + " candle evaluation)")

        # Phase D: refresh drift baseline after retraining
        if self.drift_engine and df is not None:
            self.drift_engine.set_baseline(df, FEATURE_COLS)
            print("  MarketDrift:        baseline refreshed")

        # Phase D: reweight ensemble if due
        if self.adaptive_weights and self.ensemble:
            if self.adaptive_weights.should_reweight():
                aw_r = self.adaptive_weights.compute_weights(self.ensemble._weights)
                if aw_r.get("status") == "reweighted":
                    self.ensemble._weights = aw_r["weights"]
                    print("  AdaptiveWeights:    reweighted " + str(aw_r["weights"]))

    def run_status(self):
        rsts = self.risk.status() if self.risk else {}
        mem  = len(self.brain.memory.memories) if self.brain else 0
        sep  = "=" * 56
        print("\n" + sep)
        print("  QUANTEX ULTIMATE " + self.VERSION + " -- STATUS REPORT")
        print("  " + datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC"))
        print(sep)
        print("\n  ACCOUNT AND RISK")
        for k, v in rsts.items():
            print("     " + str(k).ljust(24) + " " + str(v))
        print("     " + "memories".ljust(24) + " " + str(mem))
        print("\n  PHASE A -- INTELLIGENCE UPGRADES")
        # FeatureSelector (IC)
        if self.model and self.model.feat_selector:
            rep = self.model.feat_selector.get_report()
            if rep.get("status") == "not computed yet":
                print("     FeatureSelector (IC)     Building IC scores...")
            else:
                n_sel = rep.get("selected", 0)
                n_tot = rep.get("total", 0)
                print("     FeatureSelector (IC)     " + str(n_sel) + "/" + str(n_tot) + " features active")
        else:
            print("     FeatureSelector (IC)     Not initialised")
        # Calibrator (isotonic)
        if self.model and self.model.calibrator:
            cal = self.model.calibrator
            if cal.trained:
                impr = (cal.brier_raw - cal.brier_cal) / max(cal.brier_raw, 1e-9) * 100
                print("     Calibrator (isotonic)    ACTIVE | Brier " +
                      "{:.4f}".format(cal.brier_raw) + " to " + "{:.4f}".format(cal.brier_cal) +
                      " (+" + "{:.1f}".format(impr) + "%)")
            else:
                print("     Calibrator (isotonic)    Building OOS data (need " + str(cal.MIN_SAMPLES) + " samples)")
        else:
            print("     Calibrator (isotonic)    Not initialised")
        # HMM Regime Engine
        if self.hmm_engine:
            if self.hmm_engine.trained:
                print("     HMM Regime Engine        ACTIVE | States: " + str(self.hmm_engine.state_labels))
            else:
                print("     HMM Regime Engine        Not fitted (need " + str(self.hmm_engine.MIN_TRAIN) + " candles)")
        else:
            print("     HMM Regime Engine        Not initialised")
        # Meta-Labeler
        if self.meta_labeler:
            ms = self.meta_labeler.status()
            if ms["active"]:
                print("     Meta-Labeler             ACTIVE | " +
                      str(ms["labeled_trades"]) + " trades | WR: " + ms["win_rate"])
            else:
                print("     Meta-Labeler             Building (" +
                      str(ms["labeled_trades"]) + "/" + str(ms["min_required"]) + " trades)")
        else:
            print("     Meta-Labeler             Not initialised")

        # ── Phase B status ────────────────────────────────────────────
        print("\n  PHASE B -- PERFORMANCE ENGINES")
        # Ensemble
        if self.ensemble:
            if self.ensemble.trained:
                mnames = list(self.ensemble._models.keys())
                print("     Ensemble AI              ACTIVE | Models: " + str(mnames))
                for k, w in self.ensemble._weights.items():
                    accs = self.ensemble._oos_acc.get(k, [])
                    acc  = sum(accs)/max(len(accs),1) if accs else 0
                    print("       " + k.ljust(12) + " weight=" + str(round(w,3)) +
                          " OOS_acc=" + "{:.1%}".format(acc))
            else:
                print("     Ensemble AI              Not yet trained")
        # WFV
        if self.wfv:
            approved = self.wfv.model_approved
            checked  = self.wfv.last_check or "never"
            print("     Walk-Forward Valid.      " +
                  ("APPROVED" if approved else "WARNING — model may be overfit") +
                  " | Last: " + str(checked)[:16])
        # DrawdownGuardian
        if self.guardian:
            gs = self.guardian.status()
            locks = [k for k,v in gs.items() if k.endswith("locked") and v]
            print("     DrawdownGuardian         " +
                  ("LOCKS ACTIVE: " + str(locks) if locks else "All clear") +
                  " | Consec losses: " + str(gs.get("consec_count", 0)))
        # Online Learning
        if self.online:
            ols = self.online.status()
            print("     Online Learning          Retrains: " +
                  str(ols["retrain_count"]) +
                  " | Since last: " + str(ols["trades_since_retrain"]) + " trades" +
                  (" | FROZEN: " + ols["freeze_reason"] if ols["frozen"] else ""))
        # Explainability
        recent_expls = self.explainer.get_recent(3) if self.explainer else []
        print("     Explainability Layer     " + str(len(recent_expls)) +
              " recent explanations in logs/explanations.jsonl")

        # ── Phase C status ───────────────────────────────────────────
        print("\n  PHASE C -- ADVANCED ENGINES")
        # Adaptive Regime Switcher
        if self.regime_switcher:
            rs_st = self.regime_switcher.status()
            print("     Regime Switcher          Active: " + rs_st["active_regime"])
            for reg, acc in rs_st.get("oos_accuracies", {}).items():
                trained = rs_st.get("trained", {}).get(reg, False)
                print("       " + reg.ljust(10) + " " +
                      ("trained acc=" + acc if trained else "not trained"))
        else:
            print("     Regime Switcher          Not initialised")
        # Execution Intelligence
        print("     Execution Intelligence   Last score: " +
              "{:.0f}".format(self._last_exec_score) + "/100")
        # Bayesian Sizer
        if self.bayes_sizer:
            bs = self.bayes_sizer.status()
            print("     Bayesian Sizer           Posterior WR: " + bs["posterior_win_rate"] +
                  " (alpha=" + str(bs["alpha"]) + " beta=" + str(bs["beta"]) +
                  ", n=" + str(bs["n_trades"]) + ")")
        # Trade Journal AI
        if self.journal:
            js = self.journal.status()
            print("     Trade Journal AI         " + str(js["closed"]) + " closed trades | WR: " +
                  js["overall_wr"] + " | Reports: " + str(js["reports_generated"]))
            latest = self.journal.latest_report()
            if latest:
                print("       Best regime:  " + str(latest.get("best_regime",  "n/a")))
                print("       Worst regime: " + str(latest.get("worst_regime", "n/a")))
        # Portfolio Exposure Guardian
        if self.port_guardian:
            ps = self.port_guardian.status()
            print("     Portfolio Guardian       Open: " + str(ps["open_positions"]) +
                  " | Total exposure: " + str(ps["total_exposure"]) + "%")
            for g, exp in ps.get("by_group", {}).items():
                print("       " + g.ljust(10) + " " + str(exp) + "%")
        # Monte Carlo Stress
        try:
            if os.path.exists("brain_data/montecarlo_result.json"):
                with open("brain_data/montecarlo_result.json") as f:
                    mc = json.load(f)
                print("     Monte Carlo Stress       " +
                      ("VALIDATED" if mc.get("all_passed") else "NOT VALIDATED") +
                      " | Last run: " + str(mc.get("n_trades","?")) + " trades")
            else:
                print("     Monte Carlo Stress       Not yet run (use --validate)")
        except Exception:
            print("     Monte Carlo Stress       Not yet run (use --validate)")

        # ── Phase D status ───────────────────────────────────────────
        print("\n  PHASE D -- PROTECTION AND INTELLIGENCE LAYER")
        # Data Integrity
        if self.data_integrity:
            di_st = self.data_integrity.status()
            print("     Data Integrity Engine    " + str(di_st["total_issues_logged"]) +
                  " issues logged | recent: " + str(di_st["recent_severities"][-3:]))
        # Model Registry
        if self.model_registry:
            mr_st = self.model_registry.status()
            print("     Model Registry           v" + str(mr_st["current_version"]) +
                  " active | " + str(mr_st["total_versions"]) + " versions kept")
        # Shadow Validation
        if self.shadow_val:
            sv_st = self.shadow_val.status()
            print("     Shadow Validation        " +
                  ("TRIAL ACTIVE " + sv_st["trial_progress"] if sv_st["trial_active"]
                   else "No active trial") +
                  " | labeled: " + str(sv_st["labeled_count"]))
        # Market Drift
        if self.drift_engine:
            de_st = self.drift_engine.status()
            print("     Market Drift Engine      " +
                  ("FROZEN: " + de_st["freeze_reason"][:40] if de_st["frozen"] else "Clear") +
                  " | baseline features: " + str(de_st["baseline_features"]))
        # Adaptive Weights
        if self.adaptive_weights:
            aw_st = self.adaptive_weights.status()
            print("     Adaptive Ensemble Wts    Last reweight: " +
                  str(aw_st["last_reweight"])[:16] +
                  " | weights: " + str(aw_st["current_weights"]))
        # News Shield
        if self.news_shield:
            ns_st = self.news_shield.status()
            print("     News Event Shield        " + str(ns_st["total_events_tracked"]) +
                  " events tracked | upcoming: " +
                  str([e["name"] for e in ns_st["upcoming"][:3]]))
        # Cross Asset
        if self.cross_asset:
            ca_st = self.cross_asset.status()
            print("     Cross Asset Intelligence " +
                  ("yfinance available" if ca_st["yfinance_available"] else "yfinance NOT installed") +
                  " | last fetch: " + str(ca_st["last_fetch"])[:16] if ca_st["last_fetch"] else "never")
        # Microstructure V2
        if self.microstructure and hasattr(self.microstructure, "status"):
            mv2_st = self.microstructure.status()
            print("     Microstructure V2        CVD: " + str(mv2_st["cvd_running"]) +
                  " | last aggTrade fetch: " + str(mv2_st["last_agg_fetch"])[:16]
                  if mv2_st["last_agg_fetch"] else " | aggTrades: not yet fetched")

        # ── Phase E status ───────────────────────────────────────────
        print("\n  PHASE E -- AUTONOMOUS VALIDATION AND PAPER TRADING")
        if self.trade_db:
            db_st = self.trade_db.get_stats()
            print("     Trade Database           " + str(db_st.get("total_trades_closed",0)) +
                  " closed trades | " + str(db_st.get("total_signals",0)) + " signals logged | " +
                  "rejection rate: " + str(db_st.get("rejection_rate_pct","?")) + "%")
        if self.exec_sim:
            es_st = self.exec_sim.status()
            print("     Execution Simulator      mode=" + es_st["mode"].upper() +
                  " | fills: " + str(es_st["n_fills"]) +
                  " | avg slippage: " + str(es_st["avg_slippage_pct"]) + "%")
        if self.health_ctrl:
            hc_st = self.health_ctrl.status()
            print("     System Health            " +
                  ("PAUSE: " + hc_st["pause_reason"][:40] if hc_st["paused"] else "RUNNING") +
                  " | latest score: " + str(hc_st.get("latest_score","?")))
        if self.experiment_tracker:
            et_st = self.experiment_tracker.status()
            print("     Experiment Tracker       " + str(et_st["total_experiments"]) +
                  " logged | " + str(et_st["open"]) + " open | " +
                  str(et_st["kept"]) + " kept / " + str(et_st["reverted"]) + " reverted")
        if self.broker:
            br_st = self.broker.status()
            print("     Broker Adapter           mode=" + br_st["mode"].upper() +
                  " | fills: " + str(br_st["n_fills"]))
        print("     Readiness Gate           run --readiness for full verdict")

        # ACTIVE TRADE
        if self._active_trade:
            at = self._active_trade
            d  = "LONG" if at["direction"] == 1 else "SHORT"
            print("\n  ACTIVE TRADE: " + d + " | Entry:" + str(at["entry"]) +
                  " SL:" + str(at["stop"]) + " TP:" + str(at["target"]))
        else:
            print("\n  ACTIVE TRADE: None")
        # Recent signals
        sigs = self.sig_log.last(5)
        if sigs:
            print("\n  RECENT SIGNALS (last " + str(len(sigs)) + ")")
            for s in sigs:
                ts   = str(s.get("logged_at", ""))[:16]
                appr = "OK" if s.get("approved") else "NO"
                ml   = "OK" if s.get("meta_approved", True) else "NO"
                hmm  = s.get("hmm_regime", "-")
                cal  = "OK" if s.get("calibrated") else "-"
                print("  [" + ts + "] " + str(s.get("signal","?")).ljust(5) +
                      " " + str(s.get("grade","?")) +
                      " " + "{:.0f}".format(s.get("conf",0)) + "%" +
                      " Appr:" + appr + " MetaL:" + ml +
                      " HMM:" + hmm + " Cal:" + cal)
        print("\n" + sep + "\n")
    def run_validate(self):
        """Phase C: Monte Carlo stress validation against real trade history."""
        log.info("MONTE CARLO STRESS VALIDATION")
        if not self.journal:
            print("  Trade journal not initialised — run startup first")
            return
        if not self.mc_stress:
            print("  MonteCarloStressEngine not initialised")
            return
        result = self.mc_stress.run(self.journal, self.cfg.get("initial_equity", 10000.0))
        if result.get("status") == "insufficient_data":
            print(f"\n  Cannot validate yet: {result.get('recommendation')}")
            print(f"  Run more demo trades first (--demo or live dry-run loop).\n")
        elif result.get("all_passed"):
            print(f"\n  VALIDATION PASSED — system statistically ready for testnet.")
            print(f"  Still recommended: 200+ demo trades before considering real money.\n")
        else:
            print(f"\n  VALIDATION FAILED — {len(result.get('failed_tests',[]))} criteria not met.")
            print(f"  Review failed tests above before proceeding.\n")

    def run_analytics(self):
        """Phase D: Institutional Analytics Dashboard — full professional report."""
        log.info("INSTITUTIONAL ANALYTICS DASHBOARD")
        if not self.journal:
            print("  Trade journal not initialised — run startup first")
            return
        if not self.analytics_dash:
            print("  InstitutionalAnalyticsDashboard not initialised")
            return
        report = self.analytics_dash.generate(
            self.journal, self.drift_engine, 
            self.model.calibrator if self.model else None,
            self.risk.account if self.risk else None)
        self.analytics_dash.print_report(report)
        try:
            with open("brain_data/analytics_report.json", "w") as f:
                json.dump(report, f, indent=2, default=str)
            print("  Full report saved to brain_data/analytics_report.json\n")
        except OSError:
            pass

    def run_readiness(self):
        """Phase E: Readiness Gate — the final authority on testnet readiness."""
        log.info("READINESS GATE EVALUATION")
        if not (self.trade_db and self.readiness_gate):
            print("  TradeDatabase or ReadinessGate not initialised — run startup first")
            return
        analytics_report = None
        if self.journal and self.analytics_dash:
            analytics_report = self.analytics_dash.generate(
                self.journal, self.drift_engine,
                self.model.calibrator if self.model else None,
                self.risk.account if self.risk else None)
        mc_result = None
        try:
            if os.path.exists("brain_data/montecarlo_result.json"):
                with open("brain_data/montecarlo_result.json") as f:
                    mc_result = json.load(f)
        except Exception as _load_exc:
            log.debug(f"QuantexUltimate: failed to load persisted state ({_load_exc}); continuing with defaults")
        result = self.readiness_gate.evaluate(
            self.trade_db, analytics_report, self.drift_engine,
            self.health_ctrl, mc_result)
        self.readiness_gate.print_verdict(result)
        try:
            with open("brain_data/readiness_result.json", "w") as f:
                json.dump(result, f, indent=2, default=str)
        except OSError:
            pass

    def run_ai_report(self):
        """Phase E: Generate AI Review report — analyst only, never trader."""
        log.info("AI REVIEW REPORT GENERATION")
        if not (self.trade_db and self.ai_review):
            print("  TradeDatabase or AIReviewAgent not initialised — run startup first")
            return
        analytics_report = None
        if self.journal and self.analytics_dash:
            analytics_report = self.analytics_dash.generate(
                self.journal, self.drift_engine,
                self.model.calibrator if self.model else None,
                self.risk.account if self.risk else None)
        readiness_result = None
        try:
            if os.path.exists("brain_data/readiness_result.json"):
                with open("brain_data/readiness_result.json") as f:
                    readiness_result = json.load(f)
        except Exception as _load_exc:
            log.debug(f"QuantexUltimate: failed to load persisted state ({_load_exc}); continuing with defaults")
        report = self.ai_review.generate_report(
            self.trade_db, analytics_report, self.health_ctrl,
            readiness_result, self.experiment_tracker)
        path = self.ai_review.save_report(report)
        self.ai_review.print_summary(report)
        if path:
            print(f"  Paste the contents of {path} into Claude, Gemini, or any AI for review.\n")

    def run_pocketoption(self):
        """Phase E+: PocketOption compatibility analysis — real expiry segmentation."""
        log.info("POCKETOPTION COMPATIBILITY ANALYSIS")
        if not (self.journal and self.pocketoption):
            print("  TradeJournalAI or PocketOptionAnalyzer not initialised — run startup first")
            return
        report = self.pocketoption.analyze_by_expiry(self.journal, trade_db=self.trade_db)
        self.pocketoption.print_report(report)

    def run_replay(self):
        """Phase E: Strategy replay with regime-segmented performance breakdown."""
        log.info("STRATEGY REPLAY — REGIME BREAKDOWN")
        df = self._get_closed_data()
        if df is None or len(df) < 300:
            print("  Insufficient data for replay (need 300+ candles)")
            return
        backtester = Backtester()
        def _pipeline_fn(window_df):
            return self._run_pipeline(window_df)
        result = backtester.run(df, _pipeline_fn, self.cfg.get("initial_equity", 10000.0))
        regime_report = backtester.regime_breakdown_report(result)
        backtester.print_regime_report(regime_report)
        try:
            with open("brain_data/replay_regime_report.json", "w") as f:
                json.dump(regime_report, f, indent=2, default=str)
        except OSError:
            pass

    def run_compare_versions(self, v1_id: int, v2_id: int):
        """
        Phase E+: genuine old-vs-new model comparison. Loads two REAL
        saved model snapshots (not just their logged metrics) and runs
        both against the SAME historical data, reporting which version
        would have predicted more accurately.
        """
        log.info("MODEL VERSION COMPARISON: v" + str(v1_id) + " vs v" + str(v2_id))
        if not self.model_registry:
            print("  ModelRegistryManager not initialised — run startup first")
            return

        if not (self.model_registry.has_snapshot(v1_id) and
                self.model_registry.has_snapshot(v2_id)):
            print("  Snapshot missing for v" + str(v1_id) + " or v" + str(v2_id) + ". " +
                  "Snapshots are only saved going forward from this Phase E+ " +
                  "update — older versions registered before this update " +
                  "will not have a snapshot file available.")
            return

        model_v1 = self.model_registry.load_snapshot(v1_id)
        model_v2 = self.model_registry.load_snapshot(v2_id)
        if model_v1 is None or model_v2 is None:
            print("  Failed to load one or both snapshots")
            return

        df = self._get_closed_data()
        if df is None or len(df) < 100:
            print("  Insufficient data for comparison (need 100+ candles)")
            return

        def _eval_model(model_obj, label):
            correct, total = 0, 0
            for i in range(50, len(df) - 1):
                window = df.iloc[:i+1]
                try:
                    direction, prob, conf = model_obj.predict(window)
                except Exception:
                    continue
                if direction == 0:
                    continue
                actual_up = df["close"].iloc[i+1] > df["close"].iloc[i]
                predicted_up = direction == 1
                total += 1
                if predicted_up == actual_up:
                    correct += 1
            acc = correct / max(total, 1) * 100
            return {"label": label, "n_predictions": total, "accuracy": round(acc, 1)}

        print("\n  Evaluating v" + str(v1_id) + " and v" + str(v2_id) +
              " on " + str(len(df)) + " candles of identical data...")
        result_v1 = _eval_model(model_v1, "v" + str(v1_id))
        result_v2 = _eval_model(model_v2, "v" + str(v2_id))

        sep = "=" * 56
        print("\n" + sep)
        print("  MODEL VERSION COMPARISON -- same historical data")
        print(sep)
        print("  v" + str(v1_id) + ": " + str(result_v1["n_predictions"]) +
              " predictions | accuracy: " + str(result_v1["accuracy"]) + "%")
        print("  v" + str(v2_id) + ": " + str(result_v2["n_predictions"]) +
              " predictions | accuracy: " + str(result_v2["accuracy"]) + "%")
        print(sep)
        winner = ("v" + str(v1_id) if result_v1["accuracy"] > result_v2["accuracy"]
                  else "v" + str(v2_id) if result_v2["accuracy"] > result_v1["accuracy"]
                  else "TIE")
        print("  WINNER: " + winner)
        print(sep + "\n")

        if self.experiment_tracker:
            exp_id = self.experiment_tracker.log_experiment(
                "Compared model v" + str(v1_id) + " vs v" + str(v2_id),
                before_metrics={"accuracy": result_v1["accuracy"], "version": v1_id})
            self.experiment_tracker.close_experiment(
                exp_id,
                after_metrics={"accuracy": result_v2["accuracy"], "version": v2_id})

    def run_session_report(self):
        """Phase E+: session (Asian/London/NY) performance breakdown."""
        log.info("SESSION PERFORMANCE REPORT")
        if not (self.session_analyzer and self.trade_db):
            print("  SessionAnalyzer or TradeDatabase not initialised — run startup first")
            return
        report = self.session_analyzer.analyze(self.trade_db)
        self.session_analyzer.print_report(report)

    def run_daily_report(self, force: bool = True):
        """Phase E+: generate the daily report on demand."""
        log.info("DAILY REPORT GENERATION")
        if not (self.daily_scheduler and self.trade_db and self.journal):
            print("  DailyReportScheduler, TradeDatabase, or TradeJournalAI not initialised")
            return
        report = self.daily_scheduler.generate(self.trade_db, self.journal, self.health_ctrl)
        self.daily_scheduler.print_report(report)

    def run_failure_report(self):
        """Phase E+: structured failure category breakdown."""
        log.info("FAILURE CATEGORY REPORT")
        if not self.journal:
            print("  TradeJournalAI not initialised — run startup first")
            return
        report = self.journal.failure_category_report()
        if report.get("status") != "complete":
            print("  " + str(report.get("status")) + ": " +
                  str(report.get("n_losses",0)) + " losses logged so far")
            return
        sep = "=" * 56
        print("\n" + sep + "\n  FAILURE CATEGORY BREAKDOWN\n" + sep)
        for cat, stats in report["category_breakdown"].items():
            print("  " + cat.ljust(20) + " " + str(stats["count"]).ljust(4) +
                  " (" + str(stats["pct"]) + "%)")
        print(sep + "\n  Dominant category: " + str(report["dominant_category"]) + "\n" + sep + "\n")

    def run_export_csv(self):
        """Phase E+: export trade database to CSV files."""
        log.info("EXPORTING TRADE DATABASE TO CSV")
        if not self.trade_db:
            print("  TradeDatabase not initialised — run startup first")
            return
        result = self.trade_db.export_csv()
        if result.get("success"):
            print("  Exported: " + str(result["paths"]))
        else:
            print("  Export failed: " + str(result.get("error")))

    def run_reset(self):
        if self.risk:
            self.risk.account.consec_losses  = 0
            self.risk.account.recovery_left  = 0
            self.risk.account._save()
        if self.gate:
            self.gate.reset_lockdown()
        # Phase B: reset guardian + unfreeze online learning
        if self.guardian:
            self.guardian.reset_consecutive()
            self.guardian.unlock_event()
        if self.online and self.online._frozen:
            self.online.unfreeze()
        try:
            with open("brain_data/cooldowns.json","w") as f: json.dump({},f)
        except OSError: pass
        print("  OK Phase A+B reset complete: lockdowns, guardian, learning unfrozen")

    def shutdown(self):
        log.info("Shutting down — saving all Phase A state...")
        self.running = False
        if self.watchdog: self.watchdog.stop()
        if self.model and self.model.trained:
            self.model.save()
            if self.model.calibrator.trained:      self.model.calibrator._save()
            if self.model.feat_selector.ic_scores: self.model.feat_selector._save()
        if self.risk:  self.risk.account._save()
        if self.brain: self.brain.memory._save()
        if self.hmm_engine and self.hmm_engine.trained: self.hmm_engine._save()
        if self.meta_labeler:
            self.meta_labeler._save_data()
            if self.meta_labeler.trained: self.meta_labeler._save_model()
        # Phase B saves
        if self.ensemble and self.ensemble.trained: self.ensemble._save()
        if self.wfv:     self.wfv._save()
        if self.guardian:self.guardian._save()
        if self.online:  self.online._save()
        # Phase C saves
        if self.regime_switcher: self.regime_switcher._save()
        if self.bayes_sizer:     self.bayes_sizer._save()
        if self.journal:         self.journal._save_journal(); self.journal._save_reports()
        if self.port_guardian:   self.port_guardian._save()
        # Phase D saves
        if self.model_registry:  self.model_registry._save()
        if self.shadow_val:      self.shadow_val._save()
        if self.drift_engine:    self.drift_engine._save()
        if self.adaptive_weights:self.adaptive_weights._save()
        if self.news_shield:     self.news_shield._save_events()
        if self.microstructure and hasattr(self.microstructure, "_save"): self.microstructure._save()
        # Phase E saves
        if self.health_ctrl:        self.health_ctrl._save()
        if self.experiment_tracker: self.experiment_tracker._save()
        if self.trade_db:           self.trade_db.close()
        if self.alerts:
            hmm_ok = bool(self.hmm_engine and self.hmm_engine.trained)
            cal_ok = bool(self.model and self.model.calibrator.trained)
            ml_ok  = bool(self.meta_labeler and self.meta_labeler.trained)
            tag = ("HMM:" + ("OK" if hmm_ok else "-") +
                   " Cal:" + ("OK" if cal_ok else "-") +
                   " MetaL:" + ("OK" if ml_ok else "-"))
            self.alerts.send_system(
                "QUANTEX shutdown | " + str(self._candles) + " candles | " + tag,
                AlertLevel.MEDIUM)
        log.info("Shutdown complete — all Phase A state persisted")



# ═══════════════════════════════════════════════════════════════════════
# §A1  FEATURE SELECTOR — Information Coefficient (IC) filtering
#      Removes low-predictive features from the AI model
# ═══════════════════════════════════════════════════════════════════════
class FeatureSelector:
    """
    IC = Spearman rank correlation between feature and forward return.
    IC > 0.02 = signal.  IC < 0.02 = noise.  Removes noise features.
    Periodic update every UPDATE_INTERVAL candles (throttled).
    Sample-size protection: never filters if < MIN_SAMPLES rows.
    """
    MIN_IC          = 0.02
    MIN_SAMPLES     = 100
    UPDATE_INTERVAL = 48
    ALWAYS_KEEP = {
        "regime_score","adx","atr_ratio","smc_bull_score","smc_bear_score",
        "smc_net_score","rsi","rsi_score","macd_hist","ema_bullish",
        "ema_bearish","vol_ratio","buy_pressure","returns_1","returns_3",
    }

    def __init__(self, min_ic: float = 0.02):
        self.min_ic       = min_ic
        self.ic_scores:   Dict[str, float] = {}
        self.selected:    List[str]        = []
        self._call_count  = 0
        self._path        = state_path("brain_data/feature_ic.json")
        os.makedirs(os.path.dirname(os.path.abspath(self._path)) or "brain_data", exist_ok=True)
        self._load()

    def compute_ic(self, df: pd.DataFrame, feature_cols: List[str],
                   lookahead: int = 1) -> Dict[str, float]:
        if len(df) < self.MIN_SAMPLES:
            return {}
        fwd   = df["close"].pct_change(lookahead).shift(-lookahead)
        valid = ~fwd.isna()
        fwd   = fwd[valid]
        out   = {}
        for col in feature_cols:
            if col not in df.columns:
                continue
            try:
                feat   = df[col][valid].fillna(0).astype(float)
                merged = pd.concat([feat, fwd], axis=1).dropna()
                if len(merged) < 30:
                    out[col] = 0.0; continue
                corr = float(merged.iloc[:,0].corr(merged.iloc[:,1], method="spearman"))
                out[col] = round(0.0 if np.isnan(corr) else corr, 4)
            except Exception:
                out[col] = 0.0
        return out

    def update(self, df: pd.DataFrame, feature_cols: List[str],
               force: bool = False) -> List[str]:
        self._call_count += 1
        if (not force and self._call_count % self.UPDATE_INTERVAL != 0
                and self.selected):
            return self.selected
        if len(df) < self.MIN_SAMPLES:
            self.selected = [c for c in feature_cols if c in df.columns]
            return self.selected
        self.ic_scores = self.compute_ic(df, feature_cols)
        if not self.ic_scores:
            self.selected = [c for c in feature_cols if c in df.columns]
            return self.selected
        filtered = [
            c for c in feature_cols if c in df.columns and (
                abs(self.ic_scores.get(c, 0)) >= self.min_ic
                or c in self.ALWAYS_KEEP)
        ]
        # Safety floor: always keep at least 10 features to prevent crash
        if len(filtered) < 10:
            log.warning(f"FeatureSelector: only {len(filtered)} survived IC filter "
                        f"— falling back to all {len(feature_cols)} features")
            filtered = [c for c in feature_cols if c in df.columns]
        self.selected = filtered
        removed = [c for c in feature_cols if c in df.columns
                   and abs(self.ic_scores.get(c,0)) < self.min_ic
                   and c not in self.ALWAYS_KEEP]
        top = sorted(self.ic_scores.items(), key=lambda x: abs(x[1]), reverse=True)
        log.info(f"FeatureSelector: {len(self.selected)}/{len(feature_cols)} kept | "
                 f"top3: {top[:3]} | removed {len(removed)}")
        self._save()
        return self.selected

    def get_report(self) -> dict:
        if not self.ic_scores: return {"status":"not computed yet"}
        s = sorted(self.ic_scores.items(), key=lambda x: abs(x[1]), reverse=True)
        return {"total":len(self.ic_scores),"selected":len(self.selected),
                "top_5":dict(s[:5]),"bottom_5":dict(s[-5:])}

    def _save(self):
        try:
            with open(self._path,"w") as f:
                json.dump({"ic_scores":self.ic_scores,
                           "selected_count":len(self.selected),
                           "updated_at":datetime.utcnow().isoformat()},f,indent=2)
        except OSError: pass

    def _load(self):
        try:
            if os.path.exists(self._path):
                with open(self._path,"r") as f: d=json.load(f)
                self.ic_scores = d.get("ic_scores",{})
                log.info(f"FeatureSelector: loaded IC for {len(self.ic_scores)} features")
        except Exception as _load_exc:
            log.debug(f"FeatureSelector: failed to load persisted state ({_load_exc}); continuing with defaults")


# ═══════════════════════════════════════════════════════════════════════
# §A2  PROBABILITY CALIBRATOR — isotonic regression
#      Aligns stated confidence % with actual historical win rate
# ═══════════════════════════════════════════════════════════════════════
class ProbabilityCalibrator:
    """
    Fixes the well-known ML miscalibration: "70% confidence" may
    really be only 52% win rate. Isotonic regression corrects this.
    After calibration 70% confidence → ~70% real win rate.
    Minimum 30 samples. Falls back to raw probability if untrained.
    """
    MIN_SAMPLES = 30

    def __init__(self):
        self.calibrator    = None
        self.trained       = False
        self.brier_raw     = 1.0
        self.brier_cal     = 1.0
        self.brier_cal_oof: Optional[float] = None   # RS-1.1 Phase 5
        self._path         = state_path("brain_data/calibrator.pkl")
        os.makedirs(os.path.dirname(os.path.abspath(self._path)) or "brain_data", exist_ok=True)
        if JOBLIB_OK: self._load()

    def _out_of_fold_brier(self, y_true: np.ndarray, y_prob: np.ndarray) -> Optional[float]:
        """
        RS-1.1 Phase 5 — reporting-only, honest evaluation.

        Fits a FRESH IsotonicRegression on each K-fold's training portion
        and scores it only on that fold's held-out portion, then computes
        Brier score on the aggregated out-of-fold predictions. Never
        touches self.calibrator -- the deployed object fit() constructs
        below stays a full-data fit, unchanged from before this phase.

        This exists alongside self.brier_cal (kept as-is, in-sample) not
        in place of it: SystemHealthController.compute() and a CLI report
        line both read self.brier_cal directly, and redefining it would
        shift SystemHealthController's health-score/auto-pause-warning
        behavior as an unintended side effect of what was meant to be a
        reporting-only fix. See conversation record for the explicit
        decision to keep this additive.

        Returns None (never raises) if the sample is too small to fold
        sensibly, or on any sklearn error -- reporting-only, so it must
        not be able to break fit() itself.
        """
        try:
            from sklearn.model_selection import KFold
            from sklearn.isotonic import IsotonicRegression as _IR
            n = len(y_true)
            n_splits = min(5, n // 6)
            if n_splits < 2:
                return None
            oof_pred = np.empty(n, dtype=float)
            kf = KFold(n_splits=n_splits, shuffle=True, random_state=42)
            for train_idx, test_idx in kf.split(y_prob):
                fold_cal = _IR(out_of_bounds="clip")
                fold_cal.fit(y_prob[train_idx], y_true[train_idx])
                oof_pred[test_idx] = fold_cal.transform(y_prob[test_idx])
            return float(np.mean((oof_pred - y_true) ** 2))
        except Exception as exc:
            log.debug(f"Calibrator out-of-fold evaluation skipped (non-fatal, reporting-only): {exc}")
            return None

    def fit(self, y_true: np.ndarray, y_prob: np.ndarray) -> dict:
        if not SKLEARN_OK or len(y_true) < self.MIN_SAMPLES:
            return {"status": f"need {self.MIN_SAMPLES} samples, have {len(y_true)}"}
        from sklearn.isotonic import IsotonicRegression
        y_true = np.asarray(y_true, dtype=float)
        y_prob = np.asarray(y_prob, dtype=float)
        brier = lambda yt,yp: float(np.mean((yp-yt)**2))
        self.brier_raw  = brier(y_true, y_prob)
        # Deployed calibrator: full-data fit, byte-for-byte the same as
        # before this phase -- inference behavior (calibrate/calibrate_array)
        # is unaffected.
        self.calibrator = IsotonicRegression(out_of_bounds="clip")
        self.calibrator.fit(y_prob, y_true)
        y_cal          = self.calibrator.transform(y_prob)
        self.brier_cal = brier(y_true, y_cal)   # UNCHANGED: still in-sample, kept for existing consumers
        impr = (self.brier_raw-self.brier_cal)/max(self.brier_raw,1e-9)*100

        # RS-1.1 Phase 5: additive honest metric, does not replace anything above.
        self.brier_cal_oof = self._out_of_fold_brier(y_true, y_prob)

        self.trained = True
        self._save()
        oof_str = f"{self.brier_cal_oof:.4f}" if self.brier_cal_oof is not None else "n/a (sample too small to fold)"
        log.info(f"Calibrator fitted | Brier {self.brier_raw:.4f}→{self.brier_cal:.4f} (in-sample) "
                 f"| +{impr:.1f}% | honest out-of-fold Brier={oof_str}")
        return {"brier_raw":round(self.brier_raw,4),"brier_cal":round(self.brier_cal,4),
                "improvement":round(impr,1),"status":"fitted",
                "brier_cal_oof": (round(self.brier_cal_oof,4) if self.brier_cal_oof is not None else None)}

    def calibrate(self, prob: float) -> float:
        if not self.trained or self.calibrator is None: return float(prob)
        try:
            cal = self.calibrator.transform(np.array([prob]))[0]
            return float(np.clip(cal, 0.01, 0.99))
        except Exception: return float(prob)

    def calibrate_array(self, probs: np.ndarray) -> np.ndarray:
        if not self.trained or self.calibrator is None: return probs
        try: return np.clip(self.calibrator.transform(probs), 0.01, 0.99)
        except Exception: return probs

    def _save(self):
        if not (self.trained and JOBLIB_OK): return
        try:
            joblib.dump({"cal":self.calibrator,"brier_raw":self.brier_raw,
                         "brier_cal":self.brier_cal,
                         "brier_cal_oof":self.brier_cal_oof}, self._path)  # RS-1.1 Phase 5
        except OSError as e: log.warning(f"Calibrator save: {e}")

    def _load(self):
        try:
            if os.path.exists(self._path):
                d = joblib.load(self._path)
                self.calibrator = d["cal"]
                self.brier_raw  = d.get("brier_raw", 1.0)
                self.brier_cal  = d.get("brier_cal", 1.0)
                self.brier_cal_oof = d.get("brier_cal_oof", None)  # RS-1.1 Phase 5, absent in pre-Phase-5 pkls
                self.trained    = True
                log.info("ProbabilityCalibrator loaded")
        except Exception as _load_exc:
            log.debug(f"ProbabilityCalibrator: failed to load persisted state ({_load_exc}); continuing with defaults")


# ═══════════════════════════════════════════════════════════════════════
# §A3  HMM REGIME ENGINE — Gaussian Mixture probabilistic regime
#      Detects regime shifts 3-5 candles before ADX confirms
# ═══════════════════════════════════════════════════════════════════════
class HMMRegimeEngine:
    """
    Uses sklearn GaussianMixture (3 states) as HMM proxy.
    No hmmlearn dependency required.
    States auto-labelled by volatility: range / trend / volatile.
    Viterbi-like rolling smoothing prevents rapid state flipping.
    Entropy of state probabilities = natural transition risk signal.
    """
    N_STATES   = 3
    SMOOTH_WIN = 5
    MIN_TRAIN  = 200

    def __init__(self, model_dir: str = "models"):
        model_dir = state_path(model_dir)
        self.gmm          = None
        self.trained      = False
        self.state_labels: List[str] = ["range","trend","volatile"]
        self._path        = os.path.join(model_dir, "hmm_regime.pkl")
        os.makedirs(model_dir, exist_ok=True)
        if JOBLIB_OK and SKLEARN_OK: self._load()

    def _features(self, df: pd.DataFrame) -> Optional[np.ndarray]:
        arrs = []
        for col, dflt in [("atr_ratio",1.0),("returns_3",0.0),
                           ("adx",20.0),("bb_width",0.02),("vol_ratio",1.0)]:
            if col in df.columns:
                arrs.append(df[col].fillna(dflt).clip(-10,10).values)
        if len(arrs) < 2: return None
        X = np.column_stack(arrs)
        return np.nan_to_num(X, nan=0.0, posinf=3.0, neginf=0.0)

    def fit(self, df: pd.DataFrame) -> bool:
        if not SKLEARN_OK or len(df) < self.MIN_TRAIN: return False
        from sklearn.mixture import GaussianMixture
        X = self._features(df)
        if X is None: return False
        try:
            self.gmm = GaussianMixture(n_components=self.N_STATES,
                                        covariance_type="full",
                                        n_init=5, random_state=42, max_iter=200)
            self.gmm.fit(X)
            order = np.argsort(self.gmm.means_[:,0])
            labels = [""]*self.N_STATES
            labels[order[0]]="range"; labels[order[1]]="trend"; labels[order[2]]="volatile"
            self.state_labels = labels
            self.trained = True
            self._save()
            log.info(f"HMMRegimeEngine fitted | states: {self.state_labels}")
            return True
        except Exception as exc:
            log.warning(f"HMM fit: {exc}"); return False

    def predict(self, df: pd.DataFrame) -> dict:
        if not self.trained or self.gmm is None: return self._fallback(df)
        X = self._features(df)
        if X is None: return self._fallback(df)
        if not self.state_labels or len(self.state_labels) != self.N_STATES:
            return self._fallback(df)
        try:
            probs_all  = self.gmm.predict_proba(X)
            raw_labels = np.argmax(probs_all, axis=1)
            if len(raw_labels) >= self.SMOOTH_WIN:
                smoothed = (pd.Series(raw_labels)
                            .rolling(self.SMOOTH_WIN, min_periods=1)
                            .apply(lambda x: np.bincount(x.astype(int),
                                            minlength=self.N_STATES).argmax(), raw=True)
                            .fillna(raw_labels[0]).astype(int).values)
            else:
                smoothed = raw_labels
            last_probs  = probs_all[-1]
            last_state  = int(smoothed[-1])
            regime_name = self.state_labels[last_state]
            prob_dict   = {self.state_labels[i]:round(float(last_probs[i]),3)
                           for i in range(self.N_STATES)}
            confidence  = float(np.max(last_probs))*100
            entropy     = float(-np.sum(last_probs*np.log(last_probs+1e-9)))
            max_entr    = float(-np.log(1.0/self.N_STATES))
            t_risk      = (entropy/max_entr)*100
            return {"hmm_regime":regime_name,"hmm_probs":prob_dict,
                    "hmm_transition_risk":round(t_risk,1),
                    "hmm_confidence":round(confidence,1),"hmm_available":True}
        except Exception as exc:
            log.warning(f"HMM predict: {exc}"); return self._fallback(df)

    def _fallback(self, df: pd.DataFrame) -> dict:
        r = str(df.iloc[-1].get("regime","unknown"))
        return {"hmm_regime":r,"hmm_probs":{r:1.0},
                "hmm_transition_risk":30.0,"hmm_confidence":50.0,"hmm_available":False}

    def _save(self):
        if not (self.trained and JOBLIB_OK): return
        try: joblib.dump({"gmm":self.gmm,"labels":self.state_labels},self._path)
        except OSError as e: log.warning(f"HMM save: {e}")

    def _load(self):
        try:
            if os.path.exists(self._path):
                d = joblib.load(self._path)
                self.gmm=d["gmm"]; self.state_labels=d["labels"]
                self.trained=True
                log.info("HMMRegimeEngine loaded")
        except Exception as _load_exc:
            log.debug(f"HMMRegimeEngine: failed to load persisted state ({_load_exc}); continuing with defaults")


# ═══════════════════════════════════════════════════════════════════════
# §A4  META-LABELER — Lopez de Prado (AFML 2018) meta-labeling
#      Secondary ML model filters low-quality primary signals
# ═══════════════════════════════════════════════════════════════════════
class MetaLabeler:
    """
    Primary model  → direction (BUY/SELL)
    Meta-labeler   → quality  (should I actually take this trade?)

    Trained on accumulated live trade outcomes (win=1, loss=0).
    Activates after MIN_TRADES labeled outcomes.
    Before threshold: passes all signals (safe default = never blocks).

    Features: market context at signal time + primary model confidence.
    Target  : 1=trade won, 0=trade lost.
    """
    MIN_TRADES        = 50   # raised from 30 — needs 50 for statistical reliability
    APPROVE_THRESHOLD = 0.55
    MAX_BUFFER        = 300

    META_FEATS = [
        "primary_confidence","primary_direction",
        "regime_score","adx","atr_ratio","vol_ratio",
        "rsi","rsi_score","macd_hist",
        "smc_bull_score","smc_bear_score","smc_net_score",
        "buy_pressure","body_ratio",
        "hour","session_london","session_ny","is_weekend",
        "range_position","dist_from_high","dist_from_low",
        "ema_bullish","ema_bearish",
        "hmm_confidence","hmm_transition_risk",
    ]

    def __init__(self, model_dir: str = "models"):
        model_dir           = state_path(model_dir)
        self.model          = None
        self.scaler         = None
        self.trained        = False
        self._avail_feats:  List[str] = []
        self._buffer:       List[dict] = []
        self._model_path    = os.path.join(model_dir,"meta_labeler.pkl")
        self._data_path     = state_path("brain_data/meta_label_data.json")
        os.makedirs(model_dir, exist_ok=True)
        os.makedirs(os.path.dirname(os.path.abspath(self._data_path)) or "brain_data", exist_ok=True)
        self._load_data()
        if JOBLIB_OK and SKLEARN_OK: self._load_model()

    def record_signal(self, df_row: dict, signal: str,
                       primary_conf: float, primary_dir: int,
                       hmm: Optional[dict] = None) -> str:
        sig_id = f"{datetime.utcnow().strftime('%Y%m%d_%H%M%S_%f')}_{signal}"
        feats  = {c: float(df_row.get(c,0) or 0)
                  for c in self.META_FEATS
                  if c not in ("primary_confidence","primary_direction",
                                "hmm_confidence","hmm_transition_risk")}
        feats["primary_confidence"]  = float(primary_conf)
        feats["primary_direction"]   = float(primary_dir)
        feats["hmm_confidence"]      = float((hmm or {}).get("hmm_confidence",50))
        feats["hmm_transition_risk"] = float((hmm or {}).get("hmm_transition_risk",30))
        self._buffer.append({"id":sig_id,"signal":signal,"features":feats,
                              "outcome":None,"ts":datetime.utcnow().isoformat()})
        if len(self._buffer) > self.MAX_BUFFER:
            self._buffer = self._buffer[-self.MAX_BUFFER:]
        return sig_id

    def record_outcome(self, signal_id: str, won: bool):
        for rec in self._buffer:
            if rec["id"] == signal_id:
                rec["outcome"] = int(won); self._save_data(); break
        labeled = [r for r in self._buffer if r["outcome"] is not None]
        if len(labeled) >= self.MIN_TRADES and len(labeled) % 10 == 0:
            self._train(labeled)

    def approve(self, df_row: dict, signal: str,
                 primary_conf: float, primary_dir: int,
                 hmm: Optional[dict] = None) -> dict:
        labeled = [r for r in self._buffer if r["outcome"] is not None]
        if len(labeled) < self.MIN_TRADES or not self.trained:
            return {"approved":True,
                    "meta_prob":round(primary_conf/100,3),
                    "reason":f"Meta-labeler building history ({len(labeled)}/{self.MIN_TRADES})",
                    "active":False}
        feats = {c:float(df_row.get(c,0) or 0)
                 for c in self.META_FEATS
                 if c not in ("primary_confidence","primary_direction",
                               "hmm_confidence","hmm_transition_risk")}
        feats["primary_confidence"]  = float(primary_conf)
        feats["primary_direction"]   = float(primary_dir)
        feats["hmm_confidence"]      = float((hmm or {}).get("hmm_confidence",50))
        feats["hmm_transition_risk"] = float((hmm or {}).get("hmm_transition_risk",30))
        X = np.array([[feats.get(f,0) for f in self._avail_feats]])
        try:
            Xs   = self.scaler.transform(X)
            prob = float(self.model.predict_proba(Xs)[0,1])
            appr = prob >= self.APPROVE_THRESHOLD
            return {"approved":appr,"meta_prob":round(prob,3),
                    "reason":f"Meta-labeler: {prob:.1%} ({'approved' if appr else 'rejected'})",
                    "active":True}
        except Exception as exc:
            log.warning(f"MetaLabeler approve: {exc}")
            return {"approved":True,"meta_prob":0.5,"reason":f"error:{exc}","active":False}

    def status(self) -> dict:
        labeled = [r for r in self._buffer if r["outcome"] is not None]
        wins    = sum(1 for r in labeled if r["outcome"]==1)
        return {"active":self.trained,"labeled_trades":len(labeled),
                "min_required":self.MIN_TRADES,"buffer_total":len(self._buffer),
                "win_rate":f"{wins/max(len(labeled),1)*100:.1f}%"}

    def _train(self, labeled: List[dict]):
        if not (XGB_OK and SKLEARN_OK): return
        avail = list(labeled[0]["features"].keys())
        X = np.array([[r["features"].get(f,0) for f in avail] for r in labeled])
        y = np.array([r["outcome"] for r in labeled])
        if len(np.unique(y)) < 2:
            log.info("MetaLabeler: only one class in labels — skipping train (need wins AND losses)")
            return
        # Class balance check: need at least 20% of minority class
        class_counts = np.bincount(y.astype(int))
        minority_pct  = class_counts.min() / max(len(y), 1)
        if minority_pct < 0.20:
            log.warning(f"MetaLabeler: severe class imbalance ({minority_pct:.0%} minority) — skipping")
            return
        self.scaler = RobustScaler()
        Xs = self.scaler.fit_transform(X)
        self.model = XGBClassifier(n_estimators=100,max_depth=3,learning_rate=0.05,
                                    subsample=0.8,min_child_weight=5,
                                    eval_metric="logloss",verbosity=0,random_state=42)
        self.model.fit(Xs,y)
        self.trained=True; self._avail_feats=avail
        acc = float(np.mean(self.model.predict(Xs)==y))
        log.info(f"MetaLabeler trained | {len(labeled)} trades | acc:{acc:.1%}")
        self._save_model()

    def _save_data(self):
        try:
            with open(self._data_path,"w") as f:
                json.dump(self._buffer[-self.MAX_BUFFER:],f,default=str)
        except OSError: pass

    def _load_data(self):
        try:
            if os.path.exists(self._data_path):
                with open(self._data_path,"r") as f: self._buffer=json.load(f)
                n = sum(1 for r in self._buffer if r.get("outcome") is not None)
                log.info(f"MetaLabeler data: {len(self._buffer)} records, {n} labeled")
        except Exception as _load_exc:
            log.debug(f"MetaLabeler: failed to load persisted state ({_load_exc}); continuing with defaults")

    def _save_model(self):
        if not (self.trained and JOBLIB_OK): return
        try:
            joblib.dump({"model":self.model,"scaler":self.scaler,
                          "avail_feats":self._avail_feats},self._model_path)
        except OSError: pass

    def _load_model(self):
        try:
            if os.path.exists(self._model_path):
                d=joblib.load(self._model_path)
                self.model=d["model"]; self.scaler=d["scaler"]
                self._avail_feats=d.get("avail_feats",[])
                self.trained=True
                log.info("MetaLabeler model loaded")
        except Exception as _load_exc:
            log.debug(f"MetaLabeler: failed to load persisted state ({_load_exc}); continuing with defaults")


# ═══════════════════════════════════════════════════════════════════════

# ═══════════════════════════════════════════════════════════════════════
# PHASE B — 7 PERFORMANCE ENGINES
# WalkForwardValidation · EnsemblePrediction · DynamicRisk
# TradeQualityScorer · DrawdownGuardian · OnlineLearning · Explainability
# ═══════════════════════════════════════════════════════════════════════

# ═══════════════════════════════════════════════════════════════════════
# §B1  WALK-FORWARD VALIDATION ENGINE
#      Detects silent overfitting — most important missing piece
#      Rolls train/test windows and tracks OOS performance degradation
# ═══════════════════════════════════════════════════════════════════════
class WalkForwardValidationEngine:
    """
    Prevents the #1 cause of live trading failure: backtest looks great,
    live trading loses because the model was overfit to historical data.

    How it works:
    - Splits data into N rolling windows
    - Each window: trains on 70% left portion, tests on 30% right
    - Tracks OOS win rate, Sharpe, and calibration drift per window
    - Compares most recent window to historical average
    - Rejects model if recent OOS performance drops > threshold

    Result: model is only used in live trading if it has proven it
    generalises to unseen data across multiple time periods.
    """

    def __init__(self, n_windows: int = 4, train_frac: float = 0.70,
                 reject_threshold: float = 0.15):
        self.n_windows         = n_windows
        self.train_frac        = train_frac
        self.reject_threshold  = reject_threshold
        self.results:          List[dict] = []
        self.last_check:       Optional[str] = None
        self.model_approved:   bool = False  # fail-closed until validation passes
        self._path             = state_path("brain_data/wfv_results.json")
        os.makedirs(os.path.dirname(os.path.abspath(self._path)) or "brain_data", exist_ok=True)
        self._load()

    def validate(self, df: pd.DataFrame,
                 feature_cols: List[str]) -> dict:
        """
        Run walk-forward validation on df.
        Returns validation report dict.
        model_approved=False means model should not be used live.
        """
        if df is None or not (XGB_OK and SKLEARN_OK) or len(df) < 300:
            self.model_approved = False
            return {"model_approved": False, "status": "insufficient_data",
                    "windows": [], "recommendation": "blocked_insufficient_data"}

        avail = [c for c in feature_cols if c in df.columns]
        if len(avail) < 5:
            self.model_approved = False
            return {"model_approved": False, "status": "insufficient_features",
                    "windows": [], "recommendation": "blocked_insufficient_features"}

        # Target: next candle direction
        tgt   = (df["close"].shift(-1) > df["close"]).astype(int)
        X_all = df[avail].fillna(0).values
        y_all = tgt.values

        n     = len(X_all)
        step  = n // (self.n_windows + 1)
        window_results = []

        for w in range(self.n_windows):
            start   = w * step
            mid     = start + int(step * self.train_frac)
            end     = min(start + step + step // max(self.n_windows, 1), n - 1)

            if mid >= end or (end - mid) < 20:
                continue

            X_tr = X_all[start:mid];  y_tr = y_all[start:mid]
            X_te = X_all[mid:end];    y_te = y_all[mid:end]

            if len(np.unique(y_tr)) < 2 or len(np.unique(y_te)) < 2:
                continue

            try:
                scaler  = RobustScaler()
                X_tr_s  = scaler.fit_transform(X_tr)
                X_te_s  = scaler.transform(X_te)
                # STAGE V FIX (Finding #2): previously built a
                # from-scratch XGBClassifier(n_estimators=100, max_depth=3,
                # ...) here -- DIFFERENT hyperparameters than the
                # deployed MetaModel (n_estimators=200, max_depth=4,
                # blended 60/40 with a Random Forest, then calibrated).
                # That meant this class's "MODEL APPROVED"/"MODEL
                # REJECTED" verdict was never actually about the model
                # that trades. Now uses build_primary_estimators() --
                # the SAME factory MetaModel itself calls -- so this is
                # a genuine walk-forward evaluation of the deployed
                # architecture. (This window loop still can't blend in
                # the RF/calibration layer's exact fitted state without
                # retraining twice per window; the XGB component
                # architecture parity fix here removes the single
                # largest, most easily fixed source of the mismatch.
                # See CHANGELOG_STAGE_V.md Finding #2 for why full
                # pipeline replay is handled separately, in
                # stage_v_validation.py's PipelineParityValidator.)
                model, _rf_unused = build_primary_estimators()
                model.fit(X_tr_s, y_tr)

                probs   = model.predict_proba(X_te_s)[:, 1]
                preds   = (probs > 0.5).astype(int)
                acc     = float(accuracy_score(y_te, preds))

                # STAGE V FIX (Finding #3): the previous "Sharpe proxy"
                # was mean-centered prediction ACCURACY (not returns)
                # annualized with a fixed sqrt(252) -- correct only for
                # exactly one trade per calendar day. This system
                # trades on timeframes from 1m to 1d; sqrt(252) applied
                # to a 5-minute strategy's per-trade statistic silently
                # misstates the annualization by a large, timeframe-
                # dependent factor. Replaced with a real per-trade P&L
                # simulation (using the window's own reward:risk
                # assumption) annualized via infer_annualization_factor(),
                # which derives the multiplier from the ACTUAL elapsed
                # time and trade count in this window rather than
                # assuming daily bars. This is still a simplified,
                # single-window estimate -- it is not a claim that this
                # equals live Sharpe, only that it no longer contains a
                # unit error.
                rr_assumed = 1.5
                pnl = np.where(preds == y_te, rr_assumed, -1.0).astype(float)
                mu, sigma = float(np.mean(pnl)), float(np.std(pnl))
                window_times = (df.index[mid:end].to_pydatetime().tolist()
                               if hasattr(df.index, "to_pydatetime") else [])
                ann_factor = infer_annualization_factor(window_times)
                sharpe  = (mu / max(sigma, 1e-9)) * ann_factor

                # Calibration drift: how far is mean prob from actual win rate
                actual_wr   = float(y_te.mean())
                pred_wr     = float(probs.mean())
                cal_drift   = abs(actual_wr - pred_wr)

                window_results.append({
                    "window":      w,
                    "train_n":     int(mid - start),
                    "test_n":      int(end - mid),
                    "oos_acc":     round(acc,    4),
                    "oos_sharpe":  round(sharpe, 4),
                    "sharpe_method": "per_trade_pnl_real_annualization",
                    "cal_drift":   round(cal_drift, 4),
                    "actual_wr":   round(actual_wr, 4),
                })
                log.info(f"WFV window {w}: acc={acc:.1%} "
                         f"sharpe={sharpe:.2f} cal_drift={cal_drift:.3f}")
            except Exception as exc:
                log.warning(f"WFV window {w} failed: {exc}")

        # ── Evaluate: approve or reject (fail-closed if < 2 windows) ──
        approved     = False
        recommendation = "MODEL REJECTED: insufficient valid walk-forward windows"
        degradation  = 0.0

        if len(window_results) >= 2:
            accs     = [r["oos_acc"] for r in window_results]
            if not all(is_valid_finite_number(a) for a in accs):
                approved = False
                recommendation = "MODEL REJECTED: non-finite WFV window accuracy"
            else:
                early_acc = float(np.mean(accs[:len(accs)//2]))
                late_acc  = float(np.mean(accs[len(accs)//2:]))
                degradation = max(0.0, early_acc - late_acc)

                if not is_valid_finite_number(degradation) or degradation > self.reject_threshold:
                    approved       = False
                    recommendation = (
                        f"MODEL REJECTED: OOS accuracy degraded "
                        f"{degradation:.1%} > {self.reject_threshold:.0%} threshold. "
                        f"Model may be overfit. Retrain on recent data.")
                    log.warning(f"WFV: {recommendation}")
                else:
                    approved = True
                    recommendation = (
                        f"Model approved. Degradation {degradation:.1%} within "
                        f"{self.reject_threshold:.0%} threshold.")
        else:
            log.warning(f"WFV: {recommendation} ({len(window_results)} valid windows)")

        self.model_approved = approved
        self.last_check     = datetime.utcnow().isoformat()

        result = {
            "model_approved":  approved,
            "degradation":     round(degradation, 4),
            "recommendation":  recommendation,
            "windows":         window_results,
            "n_windows":       len(window_results),
            "status":          "complete",
            "checked_at":      self.last_check,
        }
        self.results.append(result)
        if len(self.results) > 20:
            self.results = self.results[-20:]
        self._save()
        return result

    def _save(self):
        try:
            with open(self._path, "w") as f:
                json.dump({"results": self.results[-5:],
                           "model_approved": self.model_approved,
                           "last_check": self.last_check}, f, indent=2, default=str)
        except OSError: pass

    def _load(self):
        try:
            if os.path.exists(self._path):
                with open(self._path) as f: d = json.load(f)
                self.results        = d.get("results", [])
                self.model_approved = bool(d.get("model_approved", False))
                self.last_check     = d.get("last_check")
                log.info(f"WFV loaded | approved={self.model_approved}")
        except Exception as _load_exc:
            log.debug(f"WalkForwardValidationEngine: failed to load persisted state ({_load_exc}); continuing with defaults")


# ═══════════════════════════════════════════════════════════════════════
# §B2  ENSEMBLE PREDICTION ENGINE
#      XGBoost + LightGBM + Random Forest + Logistic Regression voting
#      Much more stable than trusting a single model
# ═══════════════════════════════════════════════════════════════════════
class EnsemblePredictionEngine:
    """
    Five models vote on every signal.
    Individual models can be wrong. Five models disagreeing means HOLD.
    Five models agreeing means high-quality signal.

    Model weights are dynamic — updated based on recent OOS accuracy
    so models that are currently performing better get more vote weight.

    Requires lightgbm for LightGBM. Falls back gracefully if unavailable.
    """

    MIN_SAMPLES     = 150
    UPDATE_INTERVAL = 25   # candles between weight updates

    def __init__(self, model_dir: str = "models"):
        model_dir        = state_path(model_dir)
        self.model_dir   = model_dir
        self.trained     = False
        self.scaler      = None
        self._models:    Dict[str, Any] = {}
        self._weights:   Dict[str, float] = {}
        self._call_count = 0
        self._oos_acc:   Dict[str, List[float]] = {}
        self._path       = os.path.join(model_dir, "ensemble.pkl")
        os.makedirs(model_dir, exist_ok=True)
        self._init_models()
        if JOBLIB_OK: self._load()

    def _init_models(self):
        """Initialise all model objects."""
        if not SKLEARN_OK:
            return

        self._models = {}

        if XGB_OK:
            self._models["xgb"] = XGBClassifier(
                n_estimators=150, max_depth=4, learning_rate=0.05,
                subsample=0.8, colsample_bytree=0.8, min_child_weight=8,
                eval_metric="logloss", verbosity=0, random_state=42)

        self._models["rf"] = RandomForestClassifier(
            n_estimators=120, max_depth=5, min_samples_leaf=12,
            max_features="sqrt", random_state=42, n_jobs=-1)

        try:
            import lightgbm as lgb
            self._models["lgbm"] = lgb.LGBMClassifier(
                n_estimators=150, max_depth=4, learning_rate=0.05,
                subsample=0.8, colsample_bytree=0.8,
                min_child_samples=15, verbose=-1, random_state=42)
        except ImportError as exc:
            log.warning(f"LightGBM not installed — using XGBoost + RF + "
                        f"Logistic only (3-model ensemble instead of 4): {exc}")
        except Exception as exc:
            # RELEASE-HARDENING FIX: LightGBM loads its native library via
            # its own ctypes-based loader, not the standard CPython
            # extension-import path, so a missing runtime dependency (the
            # OpenMP/libgomp class of problem found on one deployment
            # target during audit) can raise OSError rather than
            # ImportError -- not caught by the branch above. Uncaught,
            # this would propagate out of EnsemblePredictionEngine's
            # constructor (called with no surrounding try/except in
            # startup()) and crash the entire bot on an explicitly
            # OPTIONAL, supposed-to-degrade-gracefully dependency -- the
            # opposite of this code's own stated intent. Logged loudly
            # (WARNING, full exception type+message), not swallowed, so
            # this stays distinguishable from "package simply not
            # installed" -- see diagnose_installation.py/
            # verify_installation.py for the equivalent, already-correct
            # distinction at install-diagnostic time.
            log.warning(f"LightGBM failed to load (installed but broken -- "
                        f"often an OpenMP/native-runtime issue, not a "
                        f"missing-package one): {type(exc).__name__}: {exc}. "
                        f"Continuing with XGBoost + RF + Logistic only "
                        f"(3-model ensemble instead of 4).")

        from sklearn.linear_model import LogisticRegression
        self._models["logistic"] = LogisticRegression(
            C=0.1, max_iter=1000, random_state=42, n_jobs=-1)

        # Equal weights to start
        self._weights  = {k: 1.0 / len(self._models)
                          for k in self._models}
        self._oos_acc  = {k: [] for k in self._models}

    def train(self, df: pd.DataFrame, feature_cols: List[str],
              n_splits: int = 4) -> dict:
        """Train all ensemble members with walk-forward splits."""
        if not SKLEARN_OK or not self._models:
            return {"trained": False, "reason": "sklearn unavailable"}

        avail = [c for c in feature_cols if c in df.columns]
        if len(avail) < 5 or len(df) < self.MIN_SAMPLES:
            return {"trained": False, "reason": "insufficient data"}

        tgt   = (df["close"].shift(-1) > df["close"]).astype(int)
        X     = df[avail].fillna(0).values[:-1]
        y     = tgt.values[:-1]

        if len(np.unique(y)) < 2:
            return {"trained": False, "reason": "only one class"}

        # STAGE V FIX (Finding #2): same pattern as MetaModel -- reserve
        # a genuine, never-trained-on holdout slice so the reported
        # holdout accuracy describes the EXACT deployed ensemble
        # (weights included), not a discarded fold-fitted version of it.
        #
        # DEFECT-2 fix (pretraining integrity gate audit): embargo=1
        # matches this method's own tgt = shift(-1) label (one row
        # forward) -- same mechanism as MetaModel.train()'s fix: without
        # it, the last training row's label uses the first holdout
        # row's own close price.
        try:
            X_train, y_train, X_hold, y_hold = time_ordered_holdout_split(
                X, y, holdout_frac=0.15, embargo=1)
        except ValueError as exc:
            log.warning(f"EnsemblePredictionEngine: {exc} — proceeding "
                        f"without a held-out split.")
            X_train, y_train, X_hold, y_hold = X, y, None, None

        tscv      = TimeSeriesSplit(n_splits=n_splits)
        oos_probs: Dict[str, List[float]] = {k: [] for k in self._models}
        oos_true:  List[float] = []

        for fold, (tr, te) in enumerate(tscv.split(X_train)):
            if len(te) < 10: continue
            self.scaler   = RobustScaler()
            X_tr_s        = self.scaler.fit_transform(X_train[tr])
            X_te_s        = self.scaler.transform(X_train[te])

            for name, model in self._models.items():
                try:
                    model.fit(X_tr_s, y_train[tr])
                    p = model.predict_proba(X_te_s)[:, 1]
                    oos_probs[name].extend(p.tolist())
                except Exception as exc:
                    log.warning(f"Ensemble {name} fold {fold}: {exc}")
            oos_true.extend(y_train[te].tolist())

        # Final fit — on X_train/y_train ONLY (holdout never touched).
        self.scaler = RobustScaler()
        Xs = self.scaler.fit_transform(X_train)
        model_accs  = {}
        for name, model in self._models.items():
            try:
                model.fit(Xs, y_train)
                if oos_probs[name] and len(oos_true) == len(oos_probs[name]):
                    p    = np.array(oos_probs[name])
                    acc  = float(accuracy_score(
                        oos_true, (p > 0.5).astype(int)))
                    model_accs[name] = acc
                    self._oos_acc[name].append(acc)
                    if len(self._oos_acc[name]) > 10:
                        self._oos_acc[name] = self._oos_acc[name][-10:]
            except Exception as exc:
                log.warning(f"Ensemble {name} final fit: {exc}")

        self._update_weights(model_accs)
        self.trained = True

        # ── Score the EXACT deployed, weighted ensemble on data none of
        # its member models have ever seen in any capacity. ────────────
        holdout_acc, holdout_n = None, 0
        if X_hold is not None and len(X_hold) > 0:
            Xh_s = self.scaler.transform(X_hold)
            blended = np.zeros(len(X_hold))
            total_w = sum(self._weights.values()) or 1.0
            for name, model in self._models.items():
                try:
                    p = model.predict_proba(Xh_s)[:, 1]
                    blended += p * (self._weights.get(name, 0.0) / total_w)
                except Exception as exc:
                    log.warning(f"Ensemble {name} holdout scoring: {exc}")
            pred_h = (blended > 0.5).astype(int)
            holdout_acc = float(accuracy_score(y_hold, pred_h))
            holdout_n   = int(len(y_hold))
            log.info(f"Ensemble HOLDOUT (deployed, weighted blend, never-seen "
                    f"data): accuracy={holdout_acc:.1%} n={holdout_n}")

        self._save()
        log.info(f"Ensemble trained | models: {list(self._models.keys())} "
                 f"| weights: {self._weights} | fold_accs: {model_accs} "
                 f"| holdout_accuracy: {'n/a' if holdout_acc is None else f'{holdout_acc:.1%}'}")
        return {"trained": True, "model_accuracies": model_accs,
                "weights": self._weights, "n_models": len(self._models),
                "holdout_accuracy": holdout_acc, "holdout_n": holdout_n}

    def _update_weights(self, accs: Dict[str, float]):
        """Recompute weights proportional to recent OOS accuracy."""
        if not accs:
            return
        # Use rolling OOS accuracy for each model
        smoothed = {}
        for k in self._models:
            hist = self._oos_acc.get(k, [])
            if hist:
                smoothed[k] = float(np.mean(hist[-5:]))
            else:
                smoothed[k] = accs.get(k, 0.50)

        total = sum(smoothed.values())
        if total > 0:
            self._weights = {k: round(v / total, 3) for k, v in smoothed.items()}

    def predict(self, df: pd.DataFrame,
                feature_cols: List[str]) -> dict:
        """
        Ensemble vote prediction.
        Returns direction, probability, confidence, agreement score.
        """
        if not self.trained or self.scaler is None or not self._models:
            return {"direction": 0, "probability": 0.5,
                    "confidence": 0.0, "agreement": 0.0,
                    "model_votes": {}, "ensemble_active": False}

        avail = [c for c in feature_cols if c in df.columns]
        if len(avail) < 5:
            return {"direction": 0, "probability": 0.5,
                    "confidence": 0.0, "agreement": 0.0,
                    "model_votes": {}, "ensemble_active": False}

        X_last = df[avail].fillna(0).values[-1:]
        try:
            Xs = self.scaler.transform(X_last)
        except Exception:
            return {"direction": 0, "probability": 0.5,
                    "confidence": 0.0, "agreement": 0.0,
                    "model_votes": {}, "ensemble_active": False}

        probs     = {}
        directions= {}
        for name, model in self._models.items():
            try:
                p            = float(model.predict_proba(Xs)[0, 1])
                probs[name]  = p
                directions[name] = 1 if p > 0.55 else (-1 if p < 0.45 else 0)
            except Exception as exc:
                log.warning(f"Ensemble {name} predict: {exc}")

        if not probs:
            return {"direction": 0, "probability": 0.5,
                    "confidence": 0.0, "agreement": 0.0,
                    "model_votes": {}, "ensemble_active": False}

        # Weighted average probability
        total_w   = sum(self._weights.get(k, 0.25) for k in probs)
        weighted_p= sum(self._weights.get(k, 0.25) * p
                        for k, p in probs.items()) / max(total_w, 1e-9)

        # Agreement: what fraction of models agree on direction?
        bull_votes = sum(1 for d in directions.values() if d == 1)
        bear_votes = sum(1 for d in directions.values() if d == -1)
        n_models   = max(len(directions), 1)
        agreement  = max(bull_votes, bear_votes) / n_models

        direction  = (1 if bull_votes > bear_votes
                      else (-1 if bear_votes > bull_votes else 0))
        confidence = abs(weighted_p - 0.5) * 200

        return {
            "direction":       direction,
            "probability":     round(weighted_p, 4),
            "confidence":      round(confidence, 1),
            "agreement":       round(agreement, 3),
            "model_votes":     {k: round(p, 3) for k, p in probs.items()},
            "weights":         dict(self._weights),
            "ensemble_active": True,
        }

    def _save(self):
        if not (self.trained and JOBLIB_OK): return
        try:
            joblib.dump({"models": self._models, "scaler": self.scaler,
                         "weights": self._weights, "oos_acc": self._oos_acc},
                        self._path)
        except OSError as e:
            log.warning(f"Ensemble save: {e}")

    def _load(self):
        try:
            if os.path.exists(self._path):
                d = joblib.load(self._path)
                self._models  = d["models"]
                self.scaler   = d["scaler"]
                self._weights = d.get("weights", {})
                self._oos_acc = d.get("oos_acc",  {})
                self.trained  = True
                log.info(f"Ensemble loaded | {len(self._models)} models "
                         f"| weights: {self._weights}")
        except Exception as _load_exc:
            log.debug(f"EnsemblePredictionEngine: failed to load persisted state ({_load_exc}); continuing with defaults")


# ═══════════════════════════════════════════════════════════════════════
# §B3  DYNAMIC RISK ENGINE
#      Position size scales with signal quality — not fixed 1% always
# ═══════════════════════════════════════════════════════════════════════
class DynamicRiskEngine:
    """
    Professional risk sizing: the better the signal, the more you risk.
    The weaker the signal or worse your account health, the less.

    Multipliers applied to base risk_pct:
      Confidence ≥ 85%  → 1.00×  (full base risk)
      Confidence 75-84% → 0.60×
      Confidence 65-74% → 0.30×
      In drawdown mode  → 0.25× (overrides all above)
      Ensemble disagree → 0.50× penalty
      Poor regime       → 0.70× penalty

    Final multiplier = product of applicable factors, floor = 0.10×
    """

    def compute_multiplier(self, confidence: float,
                            ensemble_agreement: float,
                            regime: str,
                            in_drawdown: bool,
                            cfg: dict) -> dict:
        """
        Returns multiplier dict with breakdown explanation.
        """
        factors = {}

        # Confidence scaling
        if confidence >= 85:
            factors["confidence"] = cfg.get("risk_scale_high_conf", 1.00)
        elif confidence >= 75:
            factors["confidence"] = cfg.get("risk_scale_mid_conf",  0.60)
        else:
            factors["confidence"] = cfg.get("risk_scale_low_conf",  0.30)

        # Ensemble agreement penalty
        min_agree = float(cfg.get("min_model_agreement", 0.60))
        if ensemble_agreement < min_agree:
            factors["ensemble_disagreement"] = 0.50
        else:
            factors["ensemble_disagreement"] = 1.00

        # Regime quality
        regime_mult = {"trend": 1.00, "volatile": 0.80,
                       "range": 0.60, "caution": 0.30}.get(regime, 0.70)
        factors["regime"] = regime_mult

        # Drawdown override (highest priority)
        if in_drawdown:
            factors["drawdown_override"] = cfg.get("risk_scale_drawdown", 0.25)
            final = min(factors.values())   # most conservative
        else:
            del factors["ensemble_disagreement"]   # already in product
            # Multiply confidence × regime
            final = factors["confidence"] * factors["regime"]
            # Apply ensemble penalty on top
            ea_f  = 0.50 if ensemble_agreement < min_agree else 1.00
            factors["ensemble_agreement"] = ea_f
            final = final * ea_f

        final = float(np.clip(final, 0.10, 1.00))   # floor 10%, ceil 100%

        return {
            "multiplier":  round(final, 3),
            "factors":     {k: round(v, 3) for k, v in factors.items()},
            "effective_risk_pct": round(
                float(cfg.get("risk_pct", 0.01)) * final * 100, 4),
            "rationale": (
                f"conf={confidence:.0f}% "
                f"agree={ensemble_agreement:.0%} "
                f"regime={regime} "
                f"dd={'YES' if in_drawdown else 'NO'} "
                f"→ {final:.0%} of base")
        }


# ═══════════════════════════════════════════════════════════════════════
# §B4  TRADE QUALITY SCORER
#      0-100 score — only execute trades above threshold
# ═══════════════════════════════════════════════════════════════════════
class TradeQualityScorer:
    """
    Before every trade, compute a composite quality score 0-100.
    Only trades scoring above configurable threshold are executed.
    Default threshold = 70 (configurable in CONFIG).

    Components:
      Regime alignment  (25 pts) — is market suitable for this trade type?
      Trend strength    (20 pts) — ADX and EMA alignment
      Volatility fit    (15 pts) — neither too calm nor too explosive
      Ensemble agreement(25 pts) — do all models agree?
      Meta-label conf   (15 pts) — meta-labeler win probability

    Design: each component independently scored 0–1, then weighted.
    Score = weighted_sum * 100
    """

    WEIGHTS = {
        "regime":    0.25,
        "trend":     0.20,
        "volatility":0.15,
        "ensemble":  0.25,
        "meta":      0.15,
    }

    def score(self, df: pd.DataFrame,
              ensemble_result: Optional[dict],
              meta_result:     Optional[dict],
              eval_result:     Optional[dict]) -> dict:
        """
        Returns dict with:
          total_score   : 0-100 (0.0 fail-closed on missing/non-finite inputs)
          tradeable     : bool
          valid         : bool
          breakdown     : {component: score} dict
          explanation   : human-readable
        """
        if df is None or len(df) == 0 or not isinstance(eval_result, dict) or not isinstance(ensemble_result, dict):
            return {
                "total_score": 0.0,
                "tradeable": False,
                "valid": False,
                "breakdown": {},
                "explanation": "invalid_or_missing_inputs",
            }
        row       = df.iloc[-1].to_dict()
        regime    = str(eval_result.get("regime", "caution"))
        try:
            direction = int(eval_result.get("direction", 0))
        except (TypeError, ValueError):
            direction = 0
        breakdown = {}

        # ── Regime alignment ──────────────────────────────────────────
        regime_scores = {"trend": 1.0, "volatile": 0.7,
                         "range": 0.3, "caution": 0.0}
        breakdown["regime"] = regime_scores.get(regime, 0.3)

        # ── Trend strength ────────────────────────────────────────────
        raw_adx = row.get("adx", 0.0)
        adx = 0.0 if raw_adx is None else float(raw_adx)
        if not is_valid_finite_number(adx):
            return {"total_score": 0.0, "tradeable": False, "valid": False,
                    "breakdown": {}, "explanation": f"invalid_adx:{raw_adx}"}
        ema_bull   = int(row.get("ema_bullish", 0) or 0)
        ema_bear   = int(row.get("ema_bearish", 0) or 0)
        trend_s    = min(max(adx, 0.0) / 40.0, 1.0)
        if direction == 1  and not ema_bull: trend_s *= 0.6
        if direction == -1 and not ema_bear: trend_s *= 0.6
        breakdown["trend"] = float(np.clip(trend_s, 0, 1))

        # ── Volatility suitability ────────────────────────────────────
        raw_atr_ratio = row.get("atr_ratio", 1.0)
        atr_ratio = 1.0 if raw_atr_ratio is None else float(raw_atr_ratio)
        if not is_valid_finite_number(atr_ratio, positive_only=True):
            return {"total_score": 0.0, "tradeable": False, "valid": False,
                    "breakdown": {}, "explanation": f"invalid_atr_ratio:{raw_atr_ratio}"}
        if   0.8 <= atr_ratio <= 1.8:   vol_s = 1.0   # ideal
        elif 0.5 <= atr_ratio <= 2.5:   vol_s = 0.7   # acceptable
        elif atr_ratio > 3.0:           vol_s = 0.2   # too explosive
        else:                           vol_s = 0.4   # too calm
        breakdown["volatility"] = float(vol_s)

        # ── Ensemble agreement ────────────────────────────────────────
        raw_agree = ensemble_result.get("agreement", 0.5)
        agree = 0.5 if raw_agree is None else float(raw_agree)
        if not is_valid_finite_number(agree):
            return {"total_score": 0.0, "tradeable": False, "valid": False,
                    "breakdown": {}, "explanation": f"invalid_agreement:{raw_agree}"}
        n_models = len(ensemble_result.get("model_votes", {}) or {})
        ens_s    = agree if n_models >= 2 else 0.5
        breakdown["ensemble"] = float(np.clip(ens_s, 0, 1))

        # ── Meta-labeler confidence ───────────────────────────────────
        if meta_result and meta_result.get("active"):
            raw_mp = meta_result.get("meta_prob", 0.5)
            mp = 0.5 if raw_mp is None else float(raw_mp)
            if not is_valid_finite_number(mp):
                return {"total_score": 0.0, "tradeable": False, "valid": False,
                        "breakdown": {}, "explanation": f"invalid_meta_prob:{raw_mp}"}
            meta_s  = (mp - 0.5) * 2 if mp > 0.5 else 0.0
        else:
            meta_s = 0.50   # neutral when meta not yet active
        breakdown["meta"] = float(np.clip(meta_s, 0, 1))

        # ── Weighted total ────────────────────────────────────────────
        total = sum(self.WEIGHTS[k] * v for k, v in breakdown.items()) * 100
        if not is_valid_finite_number(total):
            return {"total_score": 0.0, "tradeable": False, "valid": False,
                    "breakdown": {}, "explanation": "non_finite_total_score"}
        total = float(np.clip(total, 0, 100))

        explanation = " | ".join(
            f"{k}:{v*100:.0f}" for k, v in breakdown.items())

        return {
            "total_score": round(total, 1),
            "tradeable":   total >= 70.0,
            "valid":       True,
            "breakdown":   {k: round(v * 100, 1) for k, v in breakdown.items()},
            "explanation": explanation,
        }


# ═══════════════════════════════════════════════════════════════════════
# §B5  DRAWDOWN GUARDIAN
#      Hard locks that halt trading automatically
#      The most important account-saving component
# ═══════════════════════════════════════════════════════════════════════
class DrawdownGuardian:
    """
    Five independent locks that halt trading:

    1. Daily drawdown lock     — resets midnight UTC
    2. Weekly drawdown lock    — resets Monday midnight UTC
    3. Consecutive loss lock   — 5 losses in a row → 24h pause
    4. Volatility circuit breaker — ATR ratio > 3.5× normal → pause
    5. Event lock              — manual override for news events

    All locks are independent. Any active lock blocks trading.
    Locks auto-release at correct time boundaries (no manual reset needed
    for daily/weekly). Consecutive lock requires manual reset.
    """

    def __init__(self, cfg: dict):
        self.cfg              = cfg
        self._path            = state_path("brain_data/guardian_state.json")
        # State
        self._daily_locked    = False
        self._weekly_locked   = False
        self._consec_locked   = False
        self._vol_locked      = False
        self._event_locked    = False
        self._consec_count    = 0
        self._consec_lock_until: Optional[str] = None
        self._last_day        = datetime.utcnow().date()
        self._last_week       = datetime.utcnow().isocalendar()[1]
        os.makedirs(os.path.dirname(os.path.abspath(self._path)) or "brain_data", exist_ok=True)
        self._load()

    def evaluate(self, df: pd.DataFrame,
                 daily_pnl_pct: float,
                 weekly_pnl_pct: float) -> dict:
        """
        Evaluate all guardian locks.
        Returns: {locked: bool, reason: str, locks_active: List[str]}
        """
        self._check_resets()
        active_locks = []

        # Lock 1: Daily drawdown
        daily_lim = float(self.cfg.get("guardian_daily_limit",   3.0))
        if not is_valid_finite_number(daily_pnl_pct):
            self._daily_locked = True
            active_locks.append("DAILY_DD (invalid non-finite daily P&L)")
        elif abs(min(0.0, daily_pnl_pct)) >= daily_lim:
            self._daily_locked = True
            active_locks.append(
                f"DAILY_DD ({daily_pnl_pct:.2f}% / limit -{daily_lim}%)")

        # Lock 2: Weekly drawdown
        weekly_lim = float(self.cfg.get("guardian_weekly_limit", 7.0))
        if not is_valid_finite_number(weekly_pnl_pct):
            self._weekly_locked = True
            active_locks.append("WEEKLY_DD (invalid non-finite weekly P&L)")
        elif abs(min(0.0, weekly_pnl_pct)) >= weekly_lim:
            self._weekly_locked = True
            active_locks.append(
                f"WEEKLY_DD ({weekly_pnl_pct:.2f}% / limit -{weekly_lim}%)")

        # Lock 3: Consecutive loss lock
        if self._consec_lock_until:
            until = datetime.fromisoformat(self._consec_lock_until)
            if datetime.utcnow() < until:
                self._consec_locked = True
                remaining = (until - datetime.utcnow()).total_seconds() / 3600
                active_locks.append(
                    f"CONSEC_LOSS ({self._consec_count} losses, "
                    f"{remaining:.1f}h remaining)")
            else:
                self._consec_locked      = False
                self._consec_lock_until  = None
                self._consec_count       = 0
                log.info("Guardian: consecutive loss lock expired")
        if self._consec_locked:
            pass   # already added above

        # Lock 4: Volatility circuit breaker
        if df is not None and len(df) > 0:
            raw_ar = df.iloc[-1].get("atr_ratio", 1.0)
            if not is_valid_finite_number(raw_ar, strictly_positive=True):
                self._vol_locked = True
                active_locks.append("VOLATILITY_CB (invalid non-finite ATR ratio)")
            else:
                atr_ratio = float(raw_ar)
                vol_mult  = float(self.cfg.get("guardian_volatility_mult", 3.5))
                if atr_ratio > vol_mult:
                    self._vol_locked = True
                    active_locks.append(
                        f"VOLATILITY_CB (ATR {atr_ratio:.1f}× > {vol_mult}×)")
                else:
                    self._vol_locked = False

        # Lock 5: Manual event lock
        if self._event_locked:
            active_locks.append("EVENT_LOCK (manual)")

        locked  = len(active_locks) > 0
        reason  = " | ".join(active_locks) if active_locks else "All clear"
        self._save()

        return {
            "locked":       locked,
            "reason":       reason,
            "locks_active": active_locks,
            "daily_pnl":    round(daily_pnl_pct,  2),
            "weekly_pnl":   round(weekly_pnl_pct, 2),
            "consec_losses":self._consec_count,
        }

    def record_trade_result(self, won: bool):
        """Call after every trade closes."""
        max_consec = int(self.cfg.get("guardian_consec_losses", 5))
        if won:
            self._consec_count = max(0, self._consec_count - 1)
        else:
            self._consec_count += 1
            if self._consec_count >= max_consec and not self._consec_locked:
                self._consec_locked     = True
                unlock_at = datetime.utcnow() + timedelta(hours=24)
                self._consec_lock_until = unlock_at.isoformat()
                log.warning(
                    f"Guardian: {self._consec_count} consecutive losses — "
                    f"trading paused 24h until {unlock_at.strftime('%H:%M UTC')}")
        self._save()

    def lock_event(self, reason: str = ""):
        self._event_locked = True
        log.warning(f"Guardian: event lock activated. {reason}")

    def unlock_event(self):
        self._event_locked = False
        log.info("Guardian: event lock cleared")

    def reset_consecutive(self):
        self._consec_locked      = False
        self._consec_lock_until  = None
        self._consec_count       = 0
        log.info("Guardian: consecutive loss lock manually cleared")
        self._save()

    def _check_resets(self):
        now  = datetime.utcnow()
        day  = now.date()
        week = now.isocalendar()[1]
        if day != self._last_day:
            self._daily_locked = False
            self._last_day     = day
        if week != self._last_week:
            self._weekly_locked = False
            self._last_week     = week

    def status(self) -> dict:
        return {
            "daily_locked":    self._daily_locked,
            "weekly_locked":   self._weekly_locked,
            "consec_locked":   self._consec_locked,
            "vol_locked":      self._vol_locked,
            "event_locked":    self._event_locked,
            "consec_count":    self._consec_count,
            "lock_until":      self._consec_lock_until,
        }

    def _save(self):
        try:
            atomic_write_json(self._path, {
                "consec_count":      self._consec_count,
                "consec_locked":     self._consec_locked,
                "consec_lock_until": self._consec_lock_until,
                "event_locked":      self._event_locked,
            }, indent=2, allow_nan=False)
        except Exception as exc:
            log.warning(f"DrawdownGuardian save failed: {exc}")

    def _load(self):
        try:
            if os.path.exists(self._path):
                with open(self._path) as f: d = json.load(f)
                self._consec_count      = int(d.get("consec_count",     0))
                self._consec_locked     = bool(d.get("consec_locked",   False))
                self._consec_lock_until = d.get("consec_lock_until")
                self._event_locked      = bool(d.get("event_locked",    False))
        except Exception as _load_exc:
            log.debug(f"DrawdownGuardian: failed to load persisted state ({_load_exc}); continuing with defaults")


# ═══════════════════════════════════════════════════════════════════════
# §B6  ONLINE LEARNING MANAGER
#      Retrains ensemble + calibrator + features every N closed trades
# ═══════════════════════════════════════════════════════════════════════
class OnlineLearningManager:
    """
    Keeps the AI current as market conditions evolve.
    Triggers a full retrain cycle every `retrain_every` closed trades.

    Safety guards:
    - Minimum trade window before retrain
    - Data quality check (need enough recent data)
    - Learning freeze if WFV rejects the new model
    - Performance delta logged every cycle
    """

    def __init__(self, cfg: dict):
        self.cfg            = cfg
        self._trades_since  = 0
        self._retrain_count = 0
        self._last_retrain  = None
        self._frozen        = False
        self._freeze_reason = ""
        self._perf_history: List[dict] = []
        self._path          = state_path("brain_data/online_learning.json")
        os.makedirs(os.path.dirname(os.path.abspath(self._path)) or "brain_data", exist_ok=True)
        self._load()

    def record_trade(self, won: bool):
        """Call after every trade closes."""
        self._trades_since += 1
        self._save()

    def should_retrain(self) -> bool:
        if self._frozen:
            return False
        threshold = int(self.cfg.get("online_retrain_every", 50))
        return self._trades_since >= threshold

    def run_retrain(self, df: pd.DataFrame,
                    ensemble: "EnsemblePredictionEngine",
                    meta_model: "MetaModel",
                    wfv: "WalkForwardValidationEngine",
                    feature_cols: List[str]) -> dict:
        """
        Full retrain cycle: ensemble + WFV validation + calibrator + features.
        Returns result dict with success/failure and performance metrics.
        """
        min_window = int(self.cfg.get("online_min_window", 30))
        if len(df) < max(min_window * 3, 150):
            return {"status": "skipped", "reason": "insufficient_data"}

        log.info(f"OnlineLearning: retrain #{self._retrain_count + 1} "
                 f"(triggered after {self._trades_since} trades)")

        # Recent data slice for training
        recent = df.tail(max(600, min_window * 10))

        # 1. Retrain ensemble
        ens_stats = ensemble.train(recent, feature_cols)

        # 2. Walk-forward validation on new model
        wfv_result = wfv.validate(recent, feature_cols)
        if not wfv_result.get("model_approved", False):
            self._frozen        = True
            self._freeze_reason = wfv_result.get("recommendation", "WFV rejected")
            log.warning(f"OnlineLearning: learning FROZEN — {self._freeze_reason}")
            return {"status": "frozen", "wfv": wfv_result, "reason": self._freeze_reason}

        # 3. Retrain base MetaModel (includes calibration)
        try:
            mm_stats = meta_model.train(recent, n_splits=3)
            meta_model.save()
        except Exception as exc:
            log.warning(f"OnlineLearning: MetaModel retrain failed: {exc}")
            mm_stats = {}

        self._trades_since  = 0
        self._retrain_count += 1
        self._last_retrain  = datetime.utcnow().isoformat()
        self._frozen        = False

        result = {
            "status":          "completed",
            "retrain_count":   self._retrain_count,
            "ensemble_models": ens_stats.get("n_models", 0),
            "wfv_approved":    wfv_result.get("model_approved"),
            "wfv_degradation": wfv_result.get("degradation"),
            "mm_accuracy":     mm_stats.get("overall_accuracy"),
            "timestamp":       self._last_retrain,
        }
        self._perf_history.append(result)
        if len(self._perf_history) > 20:
            self._perf_history = self._perf_history[-20:]
        self._save()
        log.info(f"OnlineLearning: retrain complete | {result}")
        return result

    def unfreeze(self):
        self._frozen        = False
        self._freeze_reason = ""
        self._save()
        log.info("OnlineLearning: unfrozen")

    def status(self) -> dict:
        return {
            "trades_since_retrain": self._trades_since,
            "retrain_count":        self._retrain_count,
            "last_retrain":         self._last_retrain,
            "frozen":               self._frozen,
            "freeze_reason":        self._freeze_reason,
        }

    def _save(self):
        try:
            with open(self._path, "w") as f:
                json.dump({"trades_since":   self._trades_since,
                           "retrain_count":  self._retrain_count,
                           "last_retrain":   self._last_retrain,
                           "frozen":         self._frozen,
                           "freeze_reason":  self._freeze_reason,
                           "perf_history":   self._perf_history[-5:]},
                          f, indent=2, default=str)
        except OSError: pass

    def _load(self):
        try:
            if os.path.exists(self._path):
                with open(self._path) as f: d = json.load(f)
                self._trades_since  = int(d.get("trades_since",  0))
                self._retrain_count = int(d.get("retrain_count", 0))
                self._last_retrain  = d.get("last_retrain")
                self._frozen        = bool(d.get("frozen",        False))
                self._freeze_reason = str(d.get("freeze_reason",  ""))
                self._perf_history  = d.get("perf_history",       [])
        except Exception as _load_exc:
            log.debug(f"OnlineLearningManager: failed to load persisted state ({_load_exc}); continuing with defaults")


# ═══════════════════════════════════════════════════════════════════════
# §B7  EXPLAINABILITY LAYER
#      Every trade decision fully explained and logged
# ═══════════════════════════════════════════════════════════════════════
class ExplainabilityLayer:
    """
    Records a complete human-readable explanation for every trade decision
    (approved OR blocked). Stored in logs/explanations.jsonl.

    Contains:
    - Which models voted and how
    - Regime at signal time
    - Quality score and breakdown
    - Risk multiplier and why
    - Guardian locks active
    - Why trade was approved or blocked
    - All confidence scores at decision time

    Purpose: debugging, audit trail, and learning what works.
    """

    def __init__(self):
        self._path = state_path("logs/explanations.jsonl")
        os.makedirs(os.path.dirname(os.path.abspath(self._path)) or "logs", exist_ok=True)

    def record(self, candle: int, symbol: str,
               expert: dict, ensemble_result: dict,
               quality: dict, risk_mult: dict,
               guardian: dict, final_approved: bool,
               risk_report=None) -> str:
        """
        Build and save explanation. Returns explanation_id.
        """
        ts   = datetime.utcnow().isoformat()
        e_id = f"{ts[:19].replace('T','_')}_{symbol.replace('/','')}"

        explanation = {
            "id":               e_id,
            "timestamp":        ts,
            "candle":           candle,
            "symbol":           symbol,

            # Signal decision
            "final_signal":     expert.get("final_signal",    "HOLD"),
            "final_approved":   final_approved,
            "override_reason":  expert.get("override_reason", ""),

            # Confidence chain
            "primary_confidence":   expert.get("confidence",        0),
            "ensemble_probability": ensemble_result.get("probability", 0.5),
            "ensemble_agreement":   ensemble_result.get("agreement",    0),
            "ensemble_active":      ensemble_result.get("ensemble_active", False),

            # Model votes (explainability core)
            "model_votes":      ensemble_result.get("model_votes",  {}),
            "model_weights":    ensemble_result.get("weights",      {}),

            # Regime
            "regime":           expert.get("regime",           "unknown"),
            "hmm_regime":       expert.get("hmm_regime",       "—"),
            "hmm_confidence":   expert.get("hmm_confidence",   0),
            "transition_risk":  expert.get("hmm_transition_risk", 0),

            # SMC
            "smc_bull_score":   expert.get("smc_score",        0),
            "bos_fired":        bool(expert.get("bos_fired",   False)),
            "fvg_active":       bool(expert.get("fvg_active",  False)),

            # Quality score
            "quality_score":    quality.get("total_score",     0),
            "quality_breakdown":quality.get("breakdown",       {}),
            "quality_explain":  quality.get("explanation",     ""),

            # Risk sizing
            "risk_multiplier":  risk_mult.get("multiplier",        1.0),
            "risk_factors":     risk_mult.get("factors",           {}),
            "effective_risk":   risk_mult.get("effective_risk_pct",0),
            "risk_rationale":   risk_mult.get("rationale",        ""),

            # Execution levels
            "entry_price":  getattr(risk_report, "entry_price",  0) if risk_report else 0,
            "stop_price":   getattr(risk_report, "stop_price",   0) if risk_report else 0,
            "target_price": getattr(risk_report, "target_price", 0) if risk_report else 0,
            "position_usd": getattr(risk_report, "position_size_usd", 0) if risk_report else 0,

            # Guardian
            "guardian_locked":  guardian.get("locked",       False),
            "guardian_locks":   guardian.get("locks_active", []),

            # Meta-labeler
            "meta_approved":    expert.get("meta_approved",  True),
            "meta_prob":        expert.get("meta_prob",      0.5),
            "meta_active":      expert.get("meta_active",    False),

            # Calibration
            "calibrated":       bool(expert.get("calibrated", False)),
        }

        try:
            append_jsonl_bounded(self._path, explanation)
        except OSError as exc:
            log.warning(f"ExplainabilityLayer write: {exc}")

        return e_id

    def get_recent(self, n: int = 5) -> List[dict]:
        try:
            with open(self._path) as f: lines = f.readlines()
            return [json.loads(l) for l in lines[-n:] if l.strip()]
        except Exception:
            return []

    def get_win_rate_by_quality(self, outcomes_path: str = "logs/signals.jsonl") -> dict:
        """
        Cross-reference explanations with trade outcomes to show
        which quality score ranges lead to highest win rates.
        """
        try:
            with open(outcomes_path) as f: lines = f.readlines()
            sigs = [json.loads(l) for l in lines if l.strip()]
        except Exception:
            return {}
        try:
            with open(self._path) as f: lines = f.readlines()
            expls = {json.loads(l)["id"]: json.loads(l)
                     for l in lines if l.strip()}
        except Exception:
            return {}
        bins = {"0-50": [], "50-70": [], "70-85": [], "85-100": []}
        for sig in sigs:
            eid = sig.get("explanation_id", "")
            if eid not in expls: continue
            qs  = float(expls[eid].get("quality_score", 0))
            won = bool(sig.get("approved"))
            if   qs < 50:  bins["0-50"].append(int(won))
            elif qs < 70:  bins["50-70"].append(int(won))
            elif qs < 85:  bins["70-85"].append(int(won))
            else:          bins["85-100"].append(int(won))
        return {k: f"{sum(v)/max(len(v),1)*100:.1f}% ({len(v)} trades)"
                for k, v in bins.items() if v}


# ═══════════════════════════════════════════════════════════════════════

# ═══════════════════════════════════════════════════════════════════════
# PHASE C — 7 ADVANCED PERFORMANCE ENGINES
# AdaptiveRegimeSwitcher · ExecutionIntelligenceEngine
# MicrostructureEngine · BayesianPositionSizer
# TradeJournalAI · PortfolioExposureGuardian · MonteCarloStressEngine
# ═══════════════════════════════════════════════════════════════════════

# ═══════════════════════════════════════════════════════════════════════
# §C1  ADAPTIVE REGIME SWITCHER
#      3-vote regime detection + 4 specialist sub-ensembles
#      Each specialist trained only on its own regime type
# ═══════════════════════════════════════════════════════════════════════
class AdaptiveRegimeSwitcher:
    """
    3-vote regime consensus (HMM + ADX + Volatility Percentile).
    Majority vote removes single-detector misclassification errors.
    The 3-vote regime LABEL this class produces IS used live (it feeds
    ConsensusGate's regime-based scoring adjustments).

    4 specialist sub-ensembles — each trains only on its regime:
      TrendEnsemble    → trained on ADX>25 trending candles only
      RangeEnsemble    → trained on ADX<20 ranging candles only
      BreakoutEnsemble → trained on volatility-expanding candles
      VolatileEnsemble → trained on ATR ratio >1.8 candles

    STAGE V NOTE (Finding #6): each specialist's own direction/
    probability PREDICTION (as opposed to the regime label above) is
    computed by predict() every candle but, per direct verification
    against _run_pipeline(), is NOT currently consumed by the live
    trading decision — only regime_result's confidence/votes are read.
    This was found during the Stage V audit and is deliberately left
    as-is here rather than "fixed" by wiring it into the live decision:
    doing so would be new, unvalidated trading logic (specifically
    prohibited during Stage V), not a validation-integrity fix. Instead,
    predict()'s specialist output is now clearly logged as a shadow/
    comparison signal (see QuantexUltimate._run_pipeline()) so it can be
    studied against real outcomes before any future, deliberate decision
    to wire it in -- exactly the kind of decision this project's own
    philosophy says should follow evidence, not precede it.
    """

    REGIMES        = ["trend", "range", "breakout", "volatile"]
    MIN_REGIME_N   = 80   # min candles per regime to train specialist
    VOL_PCT_WINDOW = 20   # rolling window for volatility percentile

    def __init__(self, model_dir: str = "models"):
        self.model_dir     = model_dir
        self._specialists: Dict[str, Optional[Any]] = {r: None for r in self.REGIMES}
        self._scalers:     Dict[str, Optional[Any]] = {r: None for r in self.REGIMES}
        self._oos_acc:     Dict[str, float]         = {r: 0.0  for r in self.REGIMES}
        self._trained:     Dict[str, bool]           = {r: False for r in self.REGIMES}
        model_dir           = state_path(model_dir)
        self._active_regime: str                     = "trend"
        self._path         = os.path.join(model_dir, "regime_specialists.pkl")
        os.makedirs(model_dir, exist_ok=True)
        if JOBLIB_OK and SKLEARN_OK:
            self._load()

    # ── 3-vote regime detection ───────────────────────────────────────

    def _vote_adx(self, row: dict) -> str:
        adx       = float(row.get("adx",    20) or 20)
        atr_ratio = float(row.get("atr_ratio",1) or 1)
        if atr_ratio > 1.8:                 return "volatile"
        if adx > 30:                        return "trend"
        if adx < 18:                        return "range"
        return "trend"

    def _vote_vol_percentile(self, df: pd.DataFrame) -> str:
        if "atr_ratio" not in df.columns or len(df) < self.VOL_PCT_WINDOW:
            return "trend"
        ar      = df["atr_ratio"].dropna()
        if len(ar) < 5: return "trend"
        cur     = float(ar.iloc[-1])
        pct     = float((ar < cur).mean())   # 0-1 percentile rank
        prev_ar = float(ar.iloc[-self.VOL_PCT_WINDOW] if len(ar) >= self.VOL_PCT_WINDOW else ar.iloc[0])
        expanding = cur > prev_ar * 1.15
        if pct > 0.85:                      return "volatile"
        if pct < 0.25 and expanding:        return "breakout"
        if pct < 0.35:                      return "range"
        return "trend"

    def _vote_hmm(self, hmm_result: Optional[dict]) -> str:
        if not hmm_result or not hmm_result.get("hmm_available"):
            return "trend"
        hr = str(hmm_result.get("hmm_regime", "trend")).lower()
        tr = float(hmm_result.get("hmm_transition_risk", 0))
        if tr > 70:  return "breakout"   # high transition = breakout likely
        return hr if hr in self.REGIMES else "trend"

    def detect_regime(self, df: pd.DataFrame,
                      hmm_result: Optional[dict] = None) -> dict:
        """
        3-vote majority consensus.
        Returns: {regime, votes, confidence, method}
        """
        row   = df.iloc[-1].to_dict()
        v_adx = self._vote_adx(row)
        v_vol = self._vote_vol_percentile(df)
        v_hmm = self._vote_hmm(hmm_result)
        votes = [v_adx, v_vol, v_hmm]

        counts    = {r: votes.count(r) for r in self.REGIMES}
        winner    = max(counts, key=counts.get)
        max_votes = counts[winner]
        confidence= max_votes / 3.0   # 0.33, 0.67, or 1.0

        # Unanimous = high confidence; 2/3 = medium; 1/3 = use HMM as tiebreak
        if max_votes == 1:
            winner = v_hmm   # tiebreak: trust HMM

        self._active_regime = winner
        return {
            "regime":      winner,
            "votes":       {"adx": v_adx, "vol_pct": v_vol, "hmm": v_hmm},
            "vote_counts": {k: v for k, v in counts.items() if v > 0},
            "confidence":  round(confidence * 100, 1),
            "unanimous":   max_votes == 3,
        }

    # ── Train all 4 specialists ───────────────────────────────────────

    def train_specialists(self, df: pd.DataFrame,
                          feature_cols: List[str]) -> dict:
        """
        Filter training data by regime and train each specialist.
        Returns dict of specialist training results.
        """
        if not (SKLEARN_OK and XGB_OK) or len(df) < 200:
            return {"status": "insufficient_data"}

        avail = [c for c in feature_cols if c in df.columns]
        if len(avail) < 5:
            return {"status": "insufficient_features"}

        tgt   = (df["close"].shift(-1) > df["close"]).astype(int)
        df_t  = df.copy()
        df_t["_target"] = tgt

        # Label each candle with its regime
        df_t["_regime"] = "trend"
        if "adx" in df.columns:
            df_t.loc[df["adx"] < 18, "_regime"]                 = "range"
            df_t.loc[df["adx"] > 30, "_regime"]                 = "trend"
        if "atr_ratio" in df.columns:
            df_t.loc[df["atr_ratio"] > 1.8, "_regime"]          = "volatile"
        # Breakout: compression (low ATR) followed by expansion
        if "vol_compressing" in df.columns and "vol_expanding" in df.columns:
            was_compressed = df["vol_compressing"].rolling(5).sum() >= 3
            now_expanding  = df["vol_expanding"] == 1
            df_t.loc[was_compressed & now_expanding, "_regime"] = "breakout"

        results = {}
        for regime in self.REGIMES:
            regime_df = df_t[df_t["_regime"] == regime].dropna(subset=["_target"])
            n = len(regime_df)
            if n < self.MIN_REGIME_N:
                results[regime] = {"status": f"insufficient_data ({n}/{self.MIN_REGIME_N})"}
                continue

            X = regime_df[avail].fillna(0).values
            y = regime_df["_target"].values.astype(int)
            if len(np.unique(y)) < 2:
                results[regime] = {"status": "only_one_class"}
                continue

            try:
                # STAGE V FIX (Finding #2): reserve a genuine per-regime
                # holdout before CV/final-fit, same pattern as MetaModel/
                # EnsemblePredictionEngine. Regimes right at MIN_REGIME_N
                # (80) won't have enough data for a >=50-row holdout on
                # each side -- time_ordered_holdout_split() raises in
                # that case and this falls back to no-holdout rather
                # than fabricate one, exactly like the other two classes.
                #
                # DEFECT-2 fix (pretraining integrity gate audit),
                # embargo=1, WITH A CAVEAT specific to this site: unlike
                # MetaModel/EnsemblePredictionEngine, regime_df's rows
                # are already filtered by regime membership (df_t[df_t
                # ["_regime"]==regime]) before this split runs, so
                # "row k" and "row k+1" here are adjacent in regime_df's
                # own index, NOT necessarily adjacent in real time --
                # there can be a real-time gap between them (candles of
                # OTHER regimes in between). embargo=1 still strictly
                # improves this (it removes the one row most likely to
                # straddle the boundary) but, unlike the other two
                # sites, is a best-effort reduction here rather than a
                # closed-form guarantee -- a fully rigorous fix for this
                # specific site would need a real-timestamp-based
                # embargo, not a row-count one. Flagged, not silently
                # overclaimed as complete.
                try:
                    X_tr_full, y_tr_full, X_hold, y_hold = time_ordered_holdout_split(
                        X, y, holdout_frac=0.15, embargo=1)
                except ValueError:
                    X_tr_full, y_tr_full, X_hold, y_hold = X, y, None, None

                # Walk-forward OOS accuracy for this specialist (on the
                # train portion only)
                tscv    = TimeSeriesSplit(n_splits=min(3, max(len(X_tr_full) // 40, 2)))
                oos_p, oos_t = [], []

                scaler  = RobustScaler()
                Xs_all  = scaler.fit_transform(X_tr_full)

                model   = XGBClassifier(
                    n_estimators=120, max_depth=3, learning_rate=0.05,
                    subsample=0.8, min_child_weight=8,
                    eval_metric="logloss", verbosity=0, random_state=42)

                for tr, te in tscv.split(X_tr_full):
                    if len(te) < 10: continue
                    s2 = RobustScaler()
                    model.fit(s2.fit_transform(X_tr_full[tr]), y_tr_full[tr])
                    p = model.predict_proba(s2.transform(X_tr_full[te]))[:,1]
                    oos_p.extend(p.tolist()); oos_t.extend(y_tr_full[te].tolist())

                oos_acc = float(accuracy_score(oos_t, (np.array(oos_p)>0.5).astype(int))) \
                          if oos_t else 0.0

                # Final train on the TRAIN portion only (holdout untouched)
                model.fit(Xs_all, y_tr_full)
                self._specialists[regime] = model
                self._scalers[regime]     = scaler
                self._oos_acc[regime]     = round(oos_acc, 4)
                self._trained[regime]     = True

                holdout_acc, holdout_n = None, 0
                if X_hold is not None and len(X_hold) > 0:
                    Xh_s = scaler.transform(X_hold)
                    pred_h = (model.predict_proba(Xh_s)[:, 1] > 0.5).astype(int)
                    holdout_acc = float(accuracy_score(y_hold, pred_h))
                    holdout_n = int(len(y_hold))

                results[regime] = {
                    "status": "trained",
                    "n_samples": n,
                    "oos_accuracy": round(oos_acc, 3),
                    "holdout_accuracy": holdout_acc,
                    "holdout_n": holdout_n,
                }
                log.info(f"Specialist[{regime}]: {n} samples | fold_oos_acc={oos_acc:.1%} "
                        f"| holdout_acc={'n/a' if holdout_acc is None else f'{holdout_acc:.1%}'}")
            except Exception as exc:
                log.warning(f"Specialist[{regime}] train failed: {exc}")
                results[regime] = {"status": f"failed: {exc}"}

        if any(r.get("status") == "trained" for r in results.values()):
            self._save()
        return {"specialists": results,
                "active_regime": self._active_regime,
                "trained_count": sum(1 for r in results.values()
                                     if r.get("status") == "trained")}

    # ── Predict using active specialist ──────────────────────────────

    def predict(self, df: pd.DataFrame, feature_cols: List[str],
                hmm_result: Optional[dict] = None) -> dict:
        """
        Detect regime → select specialist → predict.
        Falls back to generic prediction if specialist not trained.
        """
        regime_r = self.detect_regime(df, hmm_result)
        regime   = regime_r["regime"]

        result_base = {
            "regime_result":  regime_r,
            "active_regime":  regime,
            "specialist_used":False,
            "direction":      0,
            "probability":    0.5,
            "confidence":     0.0,
            "oos_accuracy":   self._oos_acc.get(regime, 0.0),
        }

        if not self._trained.get(regime) or self._specialists.get(regime) is None:
            log.debug(f"AdaptiveRegimeSwitcher: no specialist for {regime} — using fallback")
            return result_base

        avail = [c for c in feature_cols if c in df.columns]
        if len(avail) < 5:
            return result_base

        try:
            X      = df[avail].fillna(0).values[-1:]
            Xs     = self._scalers[regime].transform(X)
            prob   = float(self._specialists[regime].predict_proba(Xs)[0, 1])
            dir_   = 1 if prob > 0.55 else (-1 if prob < 0.45 else 0)
            conf   = abs(prob - 0.5) * 200

            result_base.update({
                "specialist_used": True,
                "direction":       dir_,
                "probability":     round(prob, 4),
                "confidence":      round(conf, 1),
            })
            return result_base
        except Exception as exc:
            log.warning(f"Specialist predict[{regime}]: {exc}")
            return result_base

    def status(self) -> dict:
        return {
            "active_regime":  self._active_regime,
            "trained":        dict(self._trained),
            "oos_accuracies": {k: f"{v:.1%}" for k, v in self._oos_acc.items()},
        }

    def _save(self):
        if not JOBLIB_OK: return
        try:
            joblib.dump({"specialists": self._specialists,
                         "scalers":     self._scalers,
                         "oos_acc":     self._oos_acc,
                         "trained":     self._trained}, self._path)
        except OSError as e:
            log.warning(f"RegimeSwitcher save: {e}")

    def _load(self):
        try:
            if os.path.exists(self._path):
                d = joblib.load(self._path)
                self._specialists = d["specialists"]
                self._scalers     = d["scalers"]
                self._oos_acc     = d.get("oos_acc",  {})
                self._trained     = d.get("trained",  {})
                n = sum(1 for v in self._trained.values() if v)
                log.info(f"AdaptiveRegimeSwitcher: {n}/4 specialists loaded")
        except Exception as _load_exc:
            log.debug(f"AdaptiveRegimeSwitcher: failed to load persisted state ({_load_exc}); continuing with defaults")


# ═══════════════════════════════════════════════════════════════════════
# §C2  EXECUTION INTELLIGENCE ENGINE
#      4-component pre-trade quality score
#      Filters entries that look valid but are expensive to execute
# ═══════════════════════════════════════════════════════════════════════
class ExecutionIntelligenceEngine:
    """
    Calculates Execution Quality Score 0-100 before every trade.

    Components:
      Spread Score    (25%) — is the spread reasonable for this asset?
      Volatility Score(25%) — is current vol suitable for this TF?
      Timing Score    (25%) — are we entering at a logical price level?
      Liquidity Score (25%) — is there enough volume to fill cleanly?

    Decision:
      ≥85  → Full size — excellent entry conditions
      60-84 → 60% size — acceptable but not ideal
      <60  → Reject — poor execution conditions

    All calculations use free OHLCV data. No external feeds needed.
    """

    WEIGHTS = {"spread": 0.25, "volatility": 0.25,
               "timing": 0.25, "liquidity": 0.25}

    FULL_SIZE_THRESHOLD   = 85
    REDUCED_SIZE_THRESHOLD= 60
    REDUCED_SIZE_FACTOR   = 0.60

    def score(self, df: pd.DataFrame,
              signal: str, direction: int,
              cfg: dict) -> dict:
        """
        Compute execution quality.
        Returns: {exec_score, size_factor, approved, breakdown, reason}
        """
        if df is None or len(df) < 5:
            return self._default(signal)

        row       = df.iloc[-1].to_dict()
        breakdown = {}

        # ── Spread Score ──────────────────────────────────────────────
        # Proxy: (high - low) / close relative to ATR
        hi    = float(row.get("high",  0) or 0)
        lo    = float(row.get("low",   0) or 0)
        cl    = float(row.get("close", 1) or 1)
        atr   = float(row.get("atr14", cl * 0.01) or cl * 0.01)
        spread_proxy = (hi - lo) / max(cl, 1)
        atr_pct      = atr / max(cl, 1)
        # Good spread: candle range within 1.5× ATR
        spread_ratio = spread_proxy / max(atr_pct, 1e-9)
        if   spread_ratio <= 1.0: breakdown["spread"] = 1.0
        elif spread_ratio <= 1.5: breakdown["spread"] = 0.8
        elif spread_ratio <= 2.5: breakdown["spread"] = 0.5
        else:                     breakdown["spread"] = 0.2

        # ── Volatility Score ──────────────────────────────────────────
        # Is current ATR in the "tradeable" zone? (not too calm, not explosive)
        ar = float(row.get("atr_ratio", 1.0) or 1.0)
        if   0.7 <= ar <= 1.6:  breakdown["volatility"] = 1.0   # ideal
        elif 0.5 <= ar <= 2.2:  breakdown["volatility"] = 0.7   # acceptable
        elif ar > 3.0:          breakdown["volatility"] = 0.15  # explosive — dangerous
        else:                   breakdown["volatility"] = 0.4   # too calm — low edge

        # ── Timing Score ─────────────────────────────────────────────
        # Are we entering at a logical price level or chasing?
        rng_pos   = float(row.get("range_position", 0.5) or 0.5)
        body_r    = float(row.get("body_ratio",     0.5) or 0.5)
        # For BUY: better to enter near range low (not at top)
        # For SELL: better to enter near range high (not at bottom)
        if direction == 1:     # BUY
            pos_score = 1.0 - rng_pos   # lower in range = better entry
        elif direction == -1:  # SELL
            pos_score = rng_pos         # higher in range = better entry
        else:
            pos_score = 0.5
        # Strong body = momentum confirmation
        timing = pos_score * 0.7 + body_r * 0.3
        breakdown["timing"] = float(np.clip(timing, 0, 1))

        # ── Liquidity Score ───────────────────────────────────────────
        vol_ratio = float(row.get("vol_ratio", 1.0) or 1.0)
        vol_spike = bool(row.get("vol_spike", False))
        if   vol_ratio >= 1.5 and not vol_spike: breakdown["liquidity"] = 1.0  # strong, not spike
        elif vol_ratio >= 1.0:                   breakdown["liquidity"] = 0.8
        elif vol_ratio >= 0.7:                   breakdown["liquidity"] = 0.5
        else:                                    breakdown["liquidity"] = 0.25  # thin market
        # Volume spike during entry can mean slippage risk
        if vol_spike: breakdown["liquidity"] *= 0.8

        # ── Composite score ───────────────────────────────────────────
        raw   = sum(self.WEIGHTS[k] * v for k, v in breakdown.items())
        score = float(np.clip(raw * 100, 0, 100))

        # ── Decision ──────────────────────────────────────────────────
        if signal not in ("BUY", "SELL"):
            approved    = False
            size_factor = 0.0
            reason      = "No signal"
        elif score >= self.FULL_SIZE_THRESHOLD:
            approved    = True
            size_factor = 1.0
            reason      = f"Execution excellent ({score:.0f}/100)"
        elif score >= self.REDUCED_SIZE_THRESHOLD:
            approved    = True
            size_factor = self.REDUCED_SIZE_FACTOR
            reason      = f"Execution acceptable — size reduced to {self.REDUCED_SIZE_FACTOR:.0%} ({score:.0f}/100)"
        else:
            approved    = False
            size_factor = 0.0
            reason      = f"Execution rejected — poor conditions ({score:.0f}/100)"

        return {
            "exec_score":  round(score, 1),
            "size_factor": round(size_factor, 2),
            "approved":    approved,
            "breakdown":   {k: round(v * 100, 1) for k, v in breakdown.items()},
            "reason":      reason,
            "atr_ratio":   round(ar, 2),
            "vol_ratio":   round(vol_ratio, 2),
        }

    def _default(self, signal: str) -> dict:
        return {"exec_score": 0.0, "size_factor": 0.0,
                "approved": False, "breakdown": {}, "reason": "HOLD: insufficient execution data (<5 rows)"}


# ═══════════════════════════════════════════════════════════════════════
# §C3  MARKET MICROSTRUCTURE ENGINE
#      Institutional-grade signals from free Binance OHLCV
#      No L2 data, no paid feeds — derived from public data
# ═══════════════════════════════════════════════════════════════════════
class MicrostructureEngine:
    """
    Extracts 4 microstructure signals invisible to indicator-only systems:

    1. Volume Delta      — buyer volume minus seller volume (directional pressure)
    2. Aggression Ratio  — how aggressively buyers vs sellers are entering
    3. Absorption        — price not moving despite large volume (hidden resistance)
    4. Liquidity Vacuum  — large candle on thin volume (false move, reversal risk)

    All signals derived from standard OHLCV which every exchange provides free.
    Feeds into MarketIntelligence.analyze() as microstructure_score.
    """

    def analyze(self, df: pd.DataFrame) -> dict:
        """
        Returns microstructure analysis dict.
        All values 0-100 where meaningful (higher = more bullish for bull signals).
        """
        if df is None or len(df) < 10:
            return self._default()

        result = {
            "volume_delta_score":   0.0,
            "aggression_score":     0.0,
            "absorption_detected":  False,
            "liquidity_vacuum":     False,
            "microstructure_score": 50.0,
            "micro_bias":           0,    # 1=bull, -1=bear, 0=neutral
            "micro_notes":          [],
        }

        try:
            # ── 1. Volume Delta ───────────────────────────────────────
            # Estimate buy vs sell volume from candle direction + body size
            df_c         = df.tail(10).copy()
            df_c["is_bull"]  = (df_c["close"] > df_c["open"]).astype(float)
            df_c["buy_vol"]  = df_c["volume"] * df_c["is_bull"]
            df_c["sell_vol"] = df_c["volume"] * (1 - df_c["is_bull"])
            total_vol        = df_c["volume"].sum()
            buy_vol_sum      = df_c["buy_vol"].sum()
            sell_vol_sum     = df_c["sell_vol"].sum()

            if total_vol > 0:
                delta_ratio  = (buy_vol_sum - sell_vol_sum) / max(total_vol, 1)
                vd_score     = float(np.clip((delta_ratio + 1) / 2 * 100, 0, 100))
                result["volume_delta_score"] = round(vd_score, 1)
                if vd_score > 65:
                    result["micro_notes"].append(f"VDelta: bullish pressure ({vd_score:.0f})")
                elif vd_score < 35:
                    result["micro_notes"].append(f"VDelta: bearish pressure ({vd_score:.0f})")

            # ── 2. Aggression Ratio ───────────────────────────────────
            # Recent 5 candles: what fraction are strong bullish vs bearish?
            df_r5      = df.tail(5).copy()
            br         = df_r5.get("body_ratio",
                                    pd.Series([0.5]*5)).fillna(0.5)
            is_bull5   = (df_r5["close"] > df_r5["open"])
            strong_bull= ((is_bull5) & (br > 0.6)).sum()
            strong_bear= ((~is_bull5) & (br > 0.6)).sum()
            total5     = max(len(df_r5), 1)

            agg_ratio  = (strong_bull - strong_bear) / total5
            agg_score  = float(np.clip((agg_ratio + 1) / 2 * 100, 0, 100))
            result["aggression_score"] = round(agg_score, 1)
            if strong_bull >= 3:
                result["micro_notes"].append(f"Aggression: {strong_bull}/5 strong bull candles")
            elif strong_bear >= 3:
                result["micro_notes"].append(f"Aggression: {strong_bear}/5 strong bear candles")

            # ── 3. Absorption Detection ───────────────────────────────
            # Price stalls (small range) despite above-average volume
            row         = df.iloc[-1]
            atr14       = float(row.get("atr14",  0) or 0)
            vol_ratio   = float(row.get("vol_ratio", 1) or 1)
            candle_range= float(row.get("candle_range", 0) or
                                (float(row.get("high",0)) - float(row.get("low",0))))
            if atr14 > 0:
                range_vs_atr  = candle_range / atr14
                # Small range (< 0.5× ATR) + high volume (>1.5×) = absorption
                absorption = (range_vs_atr < 0.5 and vol_ratio > 1.5)
                result["absorption_detected"] = absorption
                if absorption:
                    result["micro_notes"].append(
                        f"Absorption: small range ({range_vs_atr:.2f}×ATR) + high vol ({vol_ratio:.1f}×)")

            # ── 4. Liquidity Vacuum ───────────────────────────────────
            # Large candle (>1.5× ATR) + low volume (<0.7×) = false move
            if atr14 > 0:
                large_candle = candle_range > atr14 * 1.5
                thin_vol     = vol_ratio < 0.7
                vac          = large_candle and thin_vol
                result["liquidity_vacuum"] = vac
                if vac:
                    result["micro_notes"].append(
                        f"Liquidity vacuum: large candle ({range_vs_atr:.1f}×ATR) + thin vol ({vol_ratio:.1f}×) — reversal risk")

            # ── Composite microstructure score ────────────────────────
            micro = (result["volume_delta_score"] * 0.40 +
                     result["aggression_score"]   * 0.35 +
                     (50.0 if not result["absorption_detected"] else 25.0) * 0.15 +
                     (50.0 if not result["liquidity_vacuum"]    else 20.0) * 0.10)
            micro = float(np.clip(micro, 0, 100))
            result["microstructure_score"] = round(micro, 1)
            result["micro_bias"] = (1 if micro > 62 else (-1 if micro < 38 else 0))

        except Exception as exc:
            log.warning(f"MicrostructureEngine: {exc}")

        return result

    def _default(self) -> dict:
        return {"volume_delta_score": 50.0, "aggression_score": 50.0,
                "absorption_detected": False, "liquidity_vacuum": False,
                "microstructure_score": 50.0, "micro_bias": 0, "micro_notes": []}


# ═══════════════════════════════════════════════════════════════════════
# §C4  BAYESIAN POSITION SIZER
#      Replaces DynamicRiskEngine with proper Bayesian Kelly
#      Beta distribution posterior updates after every trade
# ═══════════════════════════════════════════════════════════════════════
class BayesianPositionSizer:
    """
    Proper Bayesian position sizing using Kelly criterion with calibrated
    probability and Beta distribution posterior.

    Formula:
      Kelly fraction = (p × b - (1-p)) / b
      where:
        p = calibrated win probability from model
        b = average win / average loss (R multiple)
        posterior Beta(alpha, beta) updates alpha on win, beta on loss

    Benefits over DynamicRiskEngine:
      - Size grows automatically when genuinely performing
      - Size shrinks automatically when performance deteriorates
      - No manual threshold tuning needed
      - Mathematically optimal under assumptions

    Quarter-Kelly applied for safety (classic risk management).
    Caps: min 10% of base risk, max 150% of base risk.
    """

    ALPHA0 = 3.0   # Beta prior alpha (optimistic start)
    BETA0  = 3.0   # Beta prior beta  (balanced prior)
    QUARTER_KELLY = 0.25   # fraction of full Kelly for safety

    def __init__(self):
        self.alpha   = self.ALPHA0   # wins + prior
        self.beta    = self.BETA0    # losses + prior
        self._trades: List[dict] = []
        self._path   = state_path("brain_data/bayesian_sizer.json")
        os.makedirs(os.path.dirname(os.path.abspath(self._path)) or "brain_data", exist_ok=True)
        self._load()

    def record_trade(self, won: bool, win_pct: float = 0.0,
                     loss_pct: float = 0.0):
        """Update Beta posterior after each trade closes."""
        if won:
            self.alpha += 1.0
        else:
            self.beta  += 1.0
        self._trades.append({
            "won": int(won), "win_pct": win_pct, "loss_pct": loss_pct,
            "alpha": self.alpha, "beta": self.beta,
            "ts": datetime.utcnow().isoformat(),
        })
        if len(self._trades) > 500:
            self._trades = self._trades[-500:]
        self._save()

    def compute(self, calibrated_prob: float,
                rr_ratio: float,
                base_risk_pct: float,
                cfg: dict) -> dict:
        """
        Compute Bayesian-optimal position size.

        Args:
            calibrated_prob: win probability from ProbabilityCalibrator
            rr_ratio:        reward/risk ratio (e.g. 1.5)
            base_risk_pct:   base risk from CONFIG (e.g. 0.01 = 1%)
            cfg:             CONFIG dict for limits

        Returns dict with final_fraction, kelly_raw, posterior_wr,
                rationale, and size multiplier relative to base.
        """
        # ── Posterior win rate ─────────────────────────────────────────
        posterior_wr = self.alpha / (self.alpha + self.beta)

        # ── Blend: model prob + posterior (trust posterior more as trades accumulate)
        n_trades = len(self._trades)
        if n_trades < 20:
            blend_w = 0.2    # mostly trust model early on
        elif n_trades < 50:
            blend_w = 0.4
        else:
            blend_w = 0.55   # trust posterior more with enough history

        blended_p = (1 - blend_w) * calibrated_prob + blend_w * posterior_wr
        blended_p = float(np.clip(blended_p, 0.30, 0.80))

        # ── Kelly fraction ─────────────────────────────────────────────
        b          = max(float(rr_ratio), 0.5)  # reward per unit risked
        kelly_full = (blended_p * b - (1 - blended_p)) / max(b, 1e-9)
        kelly_full = max(0.0, kelly_full)        # floor at 0

        # Quarter-Kelly for safety
        kelly_q    = kelly_full * self.QUARTER_KELLY

        # ── Apply drawdown and calibration adjustments ─────────────────
        max_k   = float(cfg.get("max_kelly",  0.05))
        min_r   = 0.10 * base_risk_pct   # floor: 10% of base
        max_r   = 1.50 * base_risk_pct   # ceiling: 150% of base

        # ── STAGE V FIX (see CHANGELOG_STAGE_V.md, Finding #1) ─────────
        # Previous formula: final_fraction = clip(base_risk_pct * kelly_q
        # / base_risk_pct * base_risk_pct, ...) — the leading
        # "base_risk_pct * kelly_q / base_risk_pct" algebraically
        # cancels to plain kelly_q, leaving a STRAY SECOND multiplication
        # by base_risk_pct (~0.01) that shrank kelly_q by ~100x before
        # clipping. Root cause: kelly_q is an ABSOLUTE fraction of
        # equity (Kelly's own units — e.g. 0.075 = "risk 7.5% of
        # equity"), not a small adjustment relative to base_risk_pct, so
        # multiplying it by base_risk_pct again had no valid dimensional
        # interpretation. Verified by direct computation: for every
        # realistic win-rate/R:R combination this system is likely to
        # actually see (52-65% win rate), the old formula clipped to the
        # 10% sizing floor regardless of edge strength, making the
        # entire Beta-posterior/Kelly apparatus above this line
        # functionally inert.
        #
        # Fix: normalize kelly_q against max_kelly (cfg["max_kelly"],
        # an EXISTING, deliberately-operator-configured ceiling on how
        # aggressive quarter-Kelly is ever allowed to push sizing) —
        # not against base_risk_pct, which represents a different,
        # unrelated concept (the static configured baseline risk). This
        # produces a genuinely differentiated multiplier: ~0.10x near
        # breakeven, ~0.83x at a 50% win rate, ~1.25x at 55%, saturating
        # at the 1.50x ceiling for strong edges — verified numerically
        # against the full range of realistic inputs before this fix
        # was applied.
        multiplier = float(np.clip(kelly_q / max(max_k, 1e-9), 0.10, 1.50))
        final_fraction = float(np.clip(base_risk_pct * multiplier, min_r, max_r))
        # Re-derive multiplier from the (possibly re-clipped) final
        # fraction so the two returned fields can never disagree, even
        # if the min_r/max_r bounds are edited independently later.
        multiplier = float(np.clip(
            final_fraction / max(base_risk_pct, 1e-9), 0.10, 1.50))

        rationale = (
            f"Bayesian: post_wr={posterior_wr:.1%} model={calibrated_prob:.1%} "
            f"blend={blended_p:.1%} kelly={kelly_full:.3f} "
            f"q-kelly={kelly_q:.3f} → {multiplier:.0%} of base risk "
            f"(n={n_trades} trades)")

        return {
            "final_risk_pct":  round(final_fraction, 5),
            "multiplier":      round(multiplier, 3),
            "kelly_raw":       round(kelly_full, 4),
            "kelly_quarter":   round(kelly_q,    4),
            "posterior_wr":    round(posterior_wr, 4),
            "blended_prob":    round(blended_p,  4),
            "n_trades":        n_trades,
            "alpha":           round(self.alpha, 1),
            "beta":            round(self.beta,  1),
            "rationale":       rationale,
        }

    def status(self) -> dict:
        wr = self.alpha / (self.alpha + self.beta)
        return {"posterior_win_rate": f"{wr:.1%}",
                "alpha": round(self.alpha, 1), "beta": round(self.beta, 1),
                "n_trades": len(self._trades)}

    def _save(self):
        try:
            with open(self._path, "w") as f:
                json.dump({"alpha": self.alpha, "beta": self.beta,
                           "trades": self._trades[-100:]}, f, indent=2, default=str)
        except OSError: pass

    def _load(self):
        try:
            if os.path.exists(self._path):
                with open(self._path) as f: d = json.load(f)
                self.alpha   = float(d.get("alpha", self.ALPHA0))
                self.beta    = float(d.get("beta",  self.BETA0))
                self._trades = d.get("trades", [])
                log.info(f"BayesianSizer loaded | α={self.alpha:.1f} β={self.beta:.1f} "
                         f"post_wr={self.alpha/(self.alpha+self.beta):.1%}")
        except Exception as _load_exc:
            log.debug(f"BayesianPositionSizer: failed to load persisted state ({_load_exc}); continuing with defaults")


# ═══════════════════════════════════════════════════════════════════════
# §C5  TRADE JOURNAL AI
#      Self-improving system — learns from every trade
#      Builds pattern library of winning vs losing conditions
# ═══════════════════════════════════════════════════════════════════════
class TradeJournalAI:
    """
    Intelligent trade journal that classifies why trades win or lose,
    builds a pattern library, and feeds insights back to the system.

    Every trade stored with full context:
      regime, confidence, features, market state, entry quality, result

    Every 100 trades generates automatic performance report:
      Best/worst regime, best/worst hours, optimal confidence range,
      which SMC conditions correlate with wins vs losses

    Feedback loop:
      → Updates MetaLabeler's understanding of good vs bad conditions
      → Feeds FeatureSelector with empirical IC from real trades
      → Reports to run_status for human review
    """

    REPORT_EVERY   = 100
    # STAGE V FIX (Finding #9): 2000 was sized for a single-symbol
    # deployment. Under Stage F1, this journal is a SHARED singleton
    # across every symbol in the watchlist, running continuously for
    # "days at a time" per the project's own design goal — 2000 entries
    # can be reached within days for a 10-symbol watchlist, after which
    # the OLDEST entries are silently dropped from memory. Every
    # journal-derived statistic (win rate, Sharpe, the Stage V
    # significance test) would then silently describe a rolling recent
    # window rather than the complete history, even though
    # TradeDatabase still has the full, permanent record on disk. Raised
    # to a size that comfortably covers months of multi-symbol
    # collection (roughly 4MB at ~200 bytes/entry — trivial), and
    # InstitutionalAnalyticsDashboard.generate() now explicitly compares
    # the in-memory count against TradeDatabase's true total and warns
    # in the report if they've ever diverged, rather than truncating
    # silently.
    MAX_JOURNAL    = 20_000

    def __init__(self):
        self._journal:  List[dict] = []
        self._reports:  List[dict] = []
        self._total_ever_appended = 0   # STAGE V Finding #9: survives trimming
        self._path_j    = state_path("brain_data/trade_journal.json")
        self._path_r    = state_path("brain_data/journal_reports.json")
        os.makedirs(os.path.dirname(os.path.abspath(self._path_j)) or "brain_data", exist_ok=True)
        self._load()

    def record(self, trade_id: str, expert: dict, df_row: dict,
               exec_result: dict, quality_result: dict,
               regime_result: dict) -> str:
        """Store complete trade context. Call at signal time (before outcome known)."""
        entry = {
            "id":             trade_id,
            "ts":             datetime.utcnow().isoformat(),
            "outcome":        None,    # filled in by record_outcome()
            "pnl_pct":        None,
            # Signal context
            "signal":         expert.get("final_signal",    "HOLD"),
            "confidence":     float(expert.get("confidence", 0)),
            "grade":          expert.get("grade",            "—"),
            "direction":      int(expert.get("direction",    0)),
            # Regime context
            "regime":         regime_result.get("regime",   "unknown"),
            "regime_votes":   regime_result.get("votes",    {}),
            "specialist_used":regime_result.get("specialist_used", False),
            "specialist_oos": float(regime_result.get("oos_accuracy", 0)),
            # Quality context
            "quality_score":  float(quality_result.get("total_score",  0)),
            "exec_score":     float(exec_result.get("exec_score",       0)),
            # Key market features
            "hour":           int(df_row.get("hour",          12)),
            "adx":            float(df_row.get("adx",          0) or 0),
            "rsi":            float(df_row.get("rsi",         50) or 50),
            "atr_ratio":      float(df_row.get("atr_ratio",    1) or 1),
            "vol_ratio":      float(df_row.get("vol_ratio",    1) or 1),
            "bos_active":     bool(df_row.get("bos_bull",0) or df_row.get("bos_bear",0)),
            "fvg_active":     bool(df_row.get("in_bull_fvg",0) or df_row.get("in_bear_fvg",0)),
            "ob_active":      bool(df_row.get("at_bull_ob",0) or df_row.get("at_bear_ob",0)),
            # HMM
            "hmm_regime":     expert.get("hmm_regime",       "—"),
            "hmm_conf":       float(expert.get("hmm_confidence",  0)),
            "hmm_trans_risk": float(expert.get("hmm_transition_risk", 0)),
            # Ensemble
            "ensemble_agree": float(expert.get("ensemble_agreement", 0)),
            # Meta-labeler
            "meta_approved":  bool(expert.get("meta_approved", True)),
            "meta_prob":      float(expert.get("meta_prob",    0.5)),
        }
        self._journal.append(entry)
        self._total_ever_appended += 1
        # STAGE V (Finding #9): MAX_JOURNAL trims the IN-MEMORY list for
        # memory hygiene, but _total_ever_appended keeps counting
        # regardless, so callers (see InstitutionalAnalyticsDashboard.
        # generate()) can detect and disclose when journal-derived
        # statistics no longer reflect the complete history rather than
        # silently reporting a rolling window as if it were everything.
        if len(self._journal) > self.MAX_JOURNAL:
            self._journal = self._journal[-self.MAX_JOURNAL:]
        self._save_journal()

        # Auto-generate report every REPORT_EVERY trades
        closed = [t for t in self._journal if t.get("outcome") is not None]
        if len(closed) > 0 and len(closed) % self.REPORT_EVERY == 0:
            self._generate_report(closed)

        return trade_id

    def record_outcome(self, trade_id: str, won: bool, pnl_pct: float = 0.0):
        """Label a recorded trade with its outcome. Call on trade close."""
        for entry in reversed(self._journal):
            if entry["id"] == trade_id:
                entry["outcome"] = int(won)
                entry["pnl_pct"] = round(float(pnl_pct), 4)
                break
        self._save_journal()

    def _generate_report(self, closed: List[dict]) -> dict:
        """Auto-generate performance analysis from trade history."""
        recent = closed[-self.REPORT_EVERY:]
        report = {
            "generated_at": datetime.utcnow().isoformat(),
            "n_trades": len(recent),
            "overall_wr": round(sum(t["outcome"] for t in recent) / max(len(recent), 1) * 100, 1),
        }

        def wr_for(subset): return (sum(t["outcome"] for t in subset) /
                                     max(len(subset), 1) * 100) if subset else 0.0

        # By regime
        by_regime = {}
        for r in ["trend", "range", "breakout", "volatile"]:
            sub = [t for t in recent if t.get("regime") == r]
            if len(sub) >= 5:
                by_regime[r] = {"wr": round(wr_for(sub), 1), "n": len(sub)}
        report["by_regime"] = by_regime

        # By hour
        by_hour = {}
        for h in range(0, 24, 3):
            sub = [t for t in recent if h <= t.get("hour", 99) < h + 3]
            if len(sub) >= 3:
                by_hour[f"{h:02d}-{h+3:02d}"] = {"wr": round(wr_for(sub), 1), "n": len(sub)}
        report["by_hour"] = by_hour

        # By confidence band
        conf_bands = {"65-74": (65, 74), "75-84": (75, 84), "85+": (85, 100)}
        by_conf = {}
        for band, (lo, hi) in conf_bands.items():
            sub = [t for t in recent if lo <= t.get("confidence", 0) <= hi]
            if len(sub) >= 3:
                by_conf[band] = {"wr": round(wr_for(sub), 1), "n": len(sub)}
        report["by_confidence"] = by_conf

        # SMC condition analysis
        for feat, label in [("bos_active","BOS"), ("fvg_active","FVG"),
                             ("ob_active","OrderBlock")]:
            sub_on  = [t for t in recent if t.get(feat)]
            sub_off = [t for t in recent if not t.get(feat)]
            if len(sub_on) >= 5 and len(sub_off) >= 5:
                report[f"wr_with_{label}"]    = round(wr_for(sub_on),  1)
                report[f"wr_without_{label}"] = round(wr_for(sub_off), 1)

        # Ensemble agreement correlation
        high_agree = [t for t in recent if t.get("ensemble_agree", 0) >= 0.75]
        low_agree  = [t for t in recent if t.get("ensemble_agree", 0) <  0.75]
        if len(high_agree) >= 3 and len(low_agree) >= 3:
            report["wr_high_ensemble_agree"] = round(wr_for(high_agree), 1)
            report["wr_low_ensemble_agree"]  = round(wr_for(low_agree),  1)

        # Best and worst conditions
        if by_regime:
            best_r  = max(by_regime, key=lambda k: by_regime[k]["wr"])
            worst_r = min(by_regime, key=lambda k: by_regime[k]["wr"])
            report["best_regime"]  = f"{best_r} ({by_regime[best_r]['wr']:.1f}%)"
            report["worst_regime"] = f"{worst_r} ({by_regime[worst_r]['wr']:.1f}%)"

        self._reports.append(report)
        if len(self._reports) > 50:
            self._reports = self._reports[-50:]
        self._save_reports()

        log.info(f"TradeJournalAI: report generated | "
                 f"WR={report['overall_wr']:.1f}% | "
                 f"best={report.get('best_regime','?')} | "
                 f"worst={report.get('worst_regime','?')}")
        return report

    def latest_report(self) -> Optional[dict]:
        return self._reports[-1] if self._reports else None

    # ── Phase E (E3): Root Cause Analysis ─────────────────────────────
    def root_cause_analysis(self, trade_id: str) -> dict:
        """
        Per-trade qualitative diagnosis: WHY did this specific trade
        win or lose? Extends the aggregate statistical reports with a
        narrative explanation for one trade.
        """
        entry = next((t for t in self._journal if t["id"] == trade_id), None)
        if not entry or entry.get("outcome") is None:
            return {"trade_id": trade_id, "status": "not_found_or_not_closed"}

        won     = bool(entry["outcome"])
        regime  = entry.get("regime", "unknown")
        conf    = entry.get("confidence", 0)
        adx     = entry.get("adx", 0)
        atr_r   = entry.get("atr_ratio", 1)
        agree   = entry.get("ensemble_agree", 0)
        bos     = entry.get("bos_active", False)
        fvg     = entry.get("fvg_active", False)

        problems   = []
        suggestion = "No specific issue identified."

        if not won:
            if regime == "range" and bos:
                problems.append("BOS signal fired during ranging market — likely false breakout")
                suggestion = "Require stronger volume confirmation for BOS signals in range regime"
            if atr_r > 2.0:
                problems.append(f"Entered during high volatility (ATR ratio {atr_r:.1f}x)")
                suggestion = "Consider reducing size or skipping entries when ATR ratio > 2.0x"
            if adx < 15:
                problems.append(f"Low ADX at entry ({adx:.0f}) — choppy, directionless market")
                suggestion = "Consider raising minimum ADX threshold for trend-dependent signals"
            if fvg and atr_r > 1.5:
                problems.append("Fair Value Gap signal in an already-volatile market — gap may not have held")
                suggestion = "Require lower volatility confirmation for FVG-based entries"
            if agree < 0.6:
                problems.append(f"Low ensemble agreement ({agree:.0%}) — models disagreed")
                suggestion = "Raise minimum ensemble agreement threshold"
            if conf < 70:
                problems.append(f"Entered at relatively low confidence ({conf:.0f}%)")
            if not problems:
                problems.append("No single dominant cause identified — may be normal variance")

        # Phase E+: structured failure category (fixed taxonomy, not free
        # text) — lets pattern_discovery() and reporting count category
        # frequencies precisely rather than parsing prose.
        category = self._classify_failure_category(entry) if not won else None

        return {
            "trade_id": trade_id, "status": "complete", "won": won,
            "regime": regime, "confidence": conf,
            "problems_identified": problems, "suggestion": suggestion,
            "failure_category": category,
        }

    FAILURE_CATEGORIES = [
        "wrong_regime", "late_entry", "fake_breakout",
        "volatility_spike", "news_event", "low_agreement", "unclassified",
    ]

    def _classify_failure_category(self, entry: dict) -> str:
        """
        Maps a losing trade to exactly one fixed category — this is
        what lets reporting count "80% of losses were fake_breakout"
        rather than re-parsing free-text problem descriptions.
        Checked in priority order; first match wins.
        """
        regime = entry.get("regime", "unknown")
        atr_r  = entry.get("atr_ratio", 1)
        bos    = entry.get("bos_active", False)
        agree  = entry.get("ensemble_agree", 1)
        hmm_tr = entry.get("hmm_trans_risk", 0)

        if atr_r > 2.5:
            return "volatility_spike"
        if regime == "range" and bos:
            return "fake_breakout"
        if hmm_tr > 60:
            return "wrong_regime"           # regime shifted under the trade
        if agree < 0.55:
            return "low_agreement"
        # "late_entry" and "news_event" require timing/event data not
        # always present on every entry — checked defensively
        if entry.get("body_ratio", 0.5) < 0.3:
            return "late_entry"             # weak momentum at entry = chasing
        return "unclassified"

    def failure_category_report(self, min_trades: int = 20) -> dict:
        """Aggregate failure categories across all closed losing trades."""
        losses = [t for t in self._journal
                 if t.get("outcome") == 0]
        if len(losses) < min_trades:
            return {"status": "insufficient_data", "n_losses": len(losses)}

        counts: Dict[str, int] = {}
        for t in losses:
            cat = self._classify_failure_category(t)
            counts[cat] = counts.get(cat, 0) + 1

        total = len(losses)
        breakdown = {cat: {"count": n, "pct": round(n/total*100, 1)}
                    for cat, n in sorted(counts.items(), key=lambda x: -x[1])}
        dominant = max(counts, key=counts.get) if counts else None

        return {"status": "complete", "n_losses": total,
                "category_breakdown": breakdown, "dominant_category": dominant}

    # ── Phase E (E3): Pattern Discovery ───────────────────────────────
    def pattern_discovery(self, min_trades: int = 30) -> dict:
        """
        Searches closed trades for statistically notable patterns —
        e.g. "80% of losses happen when volatility percentile > 90".
        Only reports patterns with enough sample size to be meaningful.
        """
        closed = [t for t in self._journal if t.get("outcome") is not None]
        if len(closed) < min_trades:
            return {"status": "insufficient_data", "n_trades": len(closed),
                    "min_required": min_trades}

        losses = [t for t in closed if t["outcome"] == 0]
        wins   = [t for t in closed if t["outcome"] == 1]
        patterns = []

        def _pct(subset, total): return len(subset) / max(len(total), 1) * 100

        # Pattern: high volatility correlation with losses
        if losses:
            high_vol_losses = [t for t in losses if t.get("atr_ratio", 1) > 1.8]
            if len(high_vol_losses) / max(len(losses), 1) > 0.5 and len(high_vol_losses) >= 5:
                patterns.append({
                    "pattern": "High volatility correlates with losses",
                    "detail": f"{_pct(high_vol_losses, losses):.0f}% of losses occur when "
                             f"ATR ratio > 1.8x ({len(high_vol_losses)}/{len(losses)} losses)"})

        # Pattern: low ensemble agreement correlation with losses
        if losses:
            low_agree_losses = [t for t in losses if t.get("ensemble_agree", 1) < 0.6]
            if len(low_agree_losses) / max(len(losses), 1) > 0.5 and len(low_agree_losses) >= 5:
                patterns.append({
                    "pattern": "Low ensemble agreement correlates with losses",
                    "detail": f"{_pct(low_agree_losses, losses):.0f}% of losses occur when "
                             f"ensemble agreement < 60% ({len(low_agree_losses)}/{len(losses)} losses)"})

        # Pattern: specific regime dominant in wins
        if wins:
            regime_counts = {}
            for t in wins:
                r = t.get("regime", "unknown")
                regime_counts[r] = regime_counts.get(r, 0) + 1
            if regime_counts:
                best_regime = max(regime_counts, key=regime_counts.get)
                pct = _pct([t for t in wins if t.get("regime")==best_regime], wins)
                if pct > 50 and regime_counts[best_regime] >= 5:
                    patterns.append({
                        "pattern": f"Wins concentrated in '{best_regime}' regime",
                        "detail": f"{pct:.0f}% of wins occur in {best_regime} regime"})

        return {"status": "complete", "n_trades": len(closed),
                "n_wins": len(wins), "n_losses": len(losses),
                "patterns_found": patterns}

    def status(self) -> dict:
        closed = [t for t in self._journal if t.get("outcome") is not None]
        wr     = sum(t["outcome"] for t in closed) / max(len(closed), 1) * 100
        return {"total_recorded": len(self._journal),
                "closed": len(closed),
                "overall_wr": f"{wr:.1f}%",
                "reports_generated": len(self._reports),
                "next_report_at": ((len(closed) // self.REPORT_EVERY) + 1) * self.REPORT_EVERY}

    def truncation_status(self) -> dict:
        """
        STAGE V (Finding #9): lets callers (InstitutionalAnalyticsDashboard.
        generate() in particular) disclose, in the actual report, whether
        journal-derived statistics reflect the complete history or a
        rolling window -- rather than silently reporting a truncated
        sample as if it were everything.
        """
        in_memory = len(self._journal)
        truncated = self._total_ever_appended > in_memory
        return {
            "in_memory_entries": in_memory,
            "total_ever_recorded_at_least": self._total_ever_appended,
            "possibly_truncated": truncated,
            "note": (
                f"Journal holds the most recent {in_memory} entries in "
                f"memory; at least {self._total_ever_appended} have been "
                f"recorded in total. Statistics below reflect only the "
                f"in-memory window. TradeDatabase has the complete, "
                f"unbounded record if a longer window is needed."
                if truncated else
                "Journal has never been truncated -- statistics below "
                "reflect the complete recorded history."),
        }

    def _save_journal(self):
        # STAGE V (Finding #9b): previously persisted only the most
        # recent 500 entries regardless of MAX_JOURNAL, an even
        # tighter cap than the (also-fixed) in-memory limit -- meaning
        # more history than necessary was at risk on an ungraceful
        # restart. Raised to a wider window; still deliberately bounded
        # (not the full MAX_JOURNAL) because this file is rewritten in
        # full on every single record() call, so its size directly
        # drives per-trade write cost. TradeDatabase remains the
        # authoritative, unbounded, durable record for anything beyond
        # this window -- this file is a richer supplementary cache
        # (SMC/quality/regime context TradeDatabase doesn't store),
        # not the system of record.
        try:
            with open(self._path_j, "w") as f:
                json.dump(self._journal[-3000:], f, default=str)
        except OSError: pass

    def _save_reports(self):
        try:
            with open(self._path_r, "w") as f:
                json.dump(self._reports[-10:], f, indent=2, default=str)
        except OSError: pass

    def _load(self):
        try:
            if os.path.exists(self._path_j):
                with open(self._path_j) as f:
                    self._journal = json.load(f)
            if os.path.exists(self._path_r):
                with open(self._path_r) as f:
                    self._reports = json.load(f)
            closed = len([t for t in self._journal if t.get("outcome") is not None])
            # STAGE V (Finding #9): the loaded file only ever holds the
            # persisted window (see _save_journal), which can be less
            # than how many entries actually existed before a restart.
            # Use the loaded count as a floor, not the true value --
            # this makes the truncation warning in
            # InstitutionalAnalyticsDashboard.generate() conservative
            # (it will warn readily rather than assume nothing was
            # ever lost), which is the correct direction to be wrong in
            # for anything feeding a "how much do I trust this
            # evidence" judgment.
            self._total_ever_appended = max(self._total_ever_appended, len(self._journal))
            log.info(f"TradeJournalAI: {len(self._journal)} entries, {closed} closed")
        except Exception as _load_exc:
            log.debug(f"TradeJournalAI: failed to load persisted state ({_load_exc}); continuing with defaults")


# ═══════════════════════════════════════════════════════════════════════
# §C6  PORTFOLIO EXPOSURE GUARDIAN
#      Prevents hidden concentration risk across correlated assets
# ═══════════════════════════════════════════════════════════════════════
class PortfolioExposureGuardian:
    """
    Tracks all open positions and prevents over-concentration.

    Problem: Trading BTC + ETH + SOL simultaneously looks like
    3 independent trades but is actually 1 giant crypto bet.
    If crypto dumps, all 3 lose simultaneously.

    Solution: Track correlation groups and limit total exposure per group.

    Groups (configurable):
      crypto:  BTC, ETH, SOL, BNB, ADA, DOGE, AVAX, MATIC, XRP, LINK
      gold:    GOLD, XAUUSD
      forex:   EUR, GBP, JPY pairs

    Max exposure per group = 3% equity (configurable).
    Individual position limit still enforced by RiskManager.
    """

    ASSET_GROUPS = {
        "crypto": ["BTC","ETH","SOL","BNB","ADA","DOGE","AVAX","MATIC","XRP","LINK",
                   "DOT","ATOM","NEAR","FTM","ALGO","VET","ICP","SAND","MANA"],
        "gold":   ["GOLD","XAUUSD","GLD","XAU"],
        "forex":  ["EUR","GBP","JPY","CHF","AUD","NZD","CAD","USD"],
        "indices":["SPX","NAS","DJI","DAX","FTSE","SP500"],
    }

    def __init__(self, cfg: dict):
        self.cfg             = cfg
        self.max_group_pct   = float(cfg.get("max_group_exposure_pct", 3.0))
        self.max_total_pct   = float(cfg.get("max_total_risk",         5.0))
        self._positions:     Dict[str, dict] = {}   # {symbol: {risk_pct, direction, ts}}
        self._path           = state_path("brain_data/portfolio_exposure.json")
        os.makedirs(os.path.dirname(os.path.abspath(self._path)) or "brain_data", exist_ok=True)
        self._load()

    def _group(self, symbol: str) -> str:
        base = symbol.replace("/USDT","").replace("/USD","").upper()
        for group, members in self.ASSET_GROUPS.items():
            if any(base.startswith(m) or base == m for m in members):
                return group
        return "other"

    def check(self, symbol: str, proposed_risk_pct: float) -> dict:
        """
        Check if adding this position would breach concentration limits.
        Returns: {allowed, reason, adjusted_risk_pct, group, group_exposure}
        """
        group        = self._group(symbol)
        group_now    = sum(p["risk_pct"] for s, p in self._positions.items()
                          if self._group(s) == group and s != symbol)
        total_now2   = sum(p["risk_pct"] for p in self._positions.values())
        if not is_valid_finite_number(proposed_risk_pct, strictly_positive=True):
            return {
                "allowed": False,
                "reason": f"Invalid proposed risk ({proposed_risk_pct}): must be strictly positive and finite",
                "adjusted_risk_pct": 0.0,
                "group": group,
                "group_exposure": group_now,
            }
        new_group    = group_now + proposed_risk_pct
        new_total    = total_now2 + proposed_risk_pct

        adjusted     = proposed_risk_pct

        if new_total > self.max_total_pct:
            headroom = max(0.0, self.max_total_pct - total_now2)
            adjusted = min(proposed_risk_pct, headroom)
            if adjusted < 0.001:
                return {
                    "allowed": False, "reason": f"Total portfolio risk limit ({self.max_total_pct}%) reached",
                    "adjusted_risk_pct": 0.0, "group": group, "group_exposure": group_now}

        if new_group > self.max_group_pct:
            headroom = max(0.0, self.max_group_pct - group_now)
            adjusted = min(adjusted, headroom)
            if adjusted < 0.001:
                return {
                    "allowed": False,
                    "reason": (f"Group '{group}' exposure limit ({self.max_group_pct}%) reached "
                               f"(current {group_now:.2f}%)"),
                    "adjusted_risk_pct": 0.0, "group": group, "group_exposure": group_now}

        reason = "Approved"
        if adjusted < proposed_risk_pct:
            reason = (f"Size reduced: group {group} at {group_now:.2f}% "
                      f"→ capped to {adjusted:.3f}%")

        return {
            "allowed": True, "reason": reason,
            "adjusted_risk_pct": round(adjusted, 4),
            "group": group, "group_exposure": round(group_now, 4)}

    def add_position(self, symbol: str, risk_pct: float, direction: int):
        self._positions[symbol] = {
            "risk_pct": risk_pct, "direction": direction,
            "ts": datetime.utcnow().isoformat(), "symbol": symbol}
        self._save()

    def remove_position(self, symbol: str):
        self._positions.pop(symbol, None)
        self._save()

    def status(self) -> dict:
        by_group = {}
        for s, p in self._positions.items():
            g = self._group(s)
            by_group[g] = by_group.get(g, 0.0) + p["risk_pct"]
        return {"open_positions":  len(self._positions),
                "total_exposure":  round(sum(p["risk_pct"] for p in self._positions.values()), 3),
                "by_group":        {k: round(v, 3) for k, v in by_group.items()},
                "positions":       list(self._positions.keys())}

    def _save(self):
        try:
            atomic_write_json(self._path, self._positions, indent=2, allow_nan=False)
        except Exception as exc:
            log.warning(f"PortfolioExposureGuardian save failed: {exc}")

    def _load(self):
        try:
            if os.path.exists(self._path):
                with open(self._path) as f:
                    self._positions = json.load(f)
        except Exception as _load_exc:
            log.debug(f"PortfolioExposureGuardian: failed to load persisted state ({_load_exc}); continuing with defaults")


# ═══════════════════════════════════════════════════════════════════════
# §C7  MONTE CARLO STRESS ENGINE
#      10,000 equity curve simulations from actual trade history
#      Statistical validation before real money deployment
# ═══════════════════════════════════════════════════════════════════════
class MonteCarloStressEngine:
    """
    Stress-tests the system by simulating thousands of alternative
    trade sequences drawn from actual trade history.

    Answers:
      - Worst 1% drawdown scenario (CVaR)
      - Account survival rate at 200/500/1000 trades
      - Probability of hitting circuit breaker (15% DD)
      - Parameter stability: does ±10% threshold change collapse performance?

    Must pass all checks before --live flag is permitted.
    CLI: python quantex_phase_c.py --validate

    Requires at least 30 closed trades for meaningful results.
    """

    MIN_TRADES = 30
    N_PATHS    = 10_000
    N_STEPS    = 100

    def run(self, trade_journal: "TradeJournalAI",
            initial_equity: float = 10_000.0) -> dict:
        """
        Run full Monte Carlo stress test.
        Returns comprehensive risk report.
        """
        closed = [t for t in trade_journal._journal
                  if t.get("outcome") is not None and t.get("pnl_pct") is not None]

        if len(closed) < self.MIN_TRADES:
            return {
                "status": "insufficient_data",
                "n_closed": len(closed),
                "min_required": self.MIN_TRADES,
                "recommendation": f"Need {self.MIN_TRADES} closed trades. Currently {len(closed)}."
            }

        # Extract return series
        returns   = np.array([float(t["pnl_pct"]) / 100 for t in closed])
        win_rate  = float(np.mean([t["outcome"] for t in closed]))
        avg_win   = float(np.mean([t["pnl_pct"] for t in closed if t["outcome"] == 1] or [0]))
        avg_loss  = float(np.mean([t["pnl_pct"] for t in closed if t["outcome"] == 0] or [0]))

        log.info(f"MonteCarloStress: {len(closed)} trades | "
                 f"WR={win_rate:.1%} avg_win={avg_win:.2f}% avg_loss={avg_loss:.2f}%")

        # ── Simulate N_PATHS × N_STEPS ────────────────────────────────
        np.random.seed(42)
        # Sample returns with replacement (bootstrap)
        sampled = np.random.choice(returns, size=(self.N_PATHS, self.N_STEPS), replace=True)
        # Compound equity curves
        equity  = initial_equity * np.cumprod(1 + sampled, axis=1)
        peak    = np.maximum.accumulate(equity, axis=1)
        dd_pct  = (peak - equity) / np.maximum(peak, 1e-9) * 100
        max_dd  = dd_pct.max(axis=1)

        # ── Metrics ───────────────────────────────────────────────────
        avg_max_dd      = float(np.mean(max_dd))
        cvar_95         = float(np.percentile(max_dd, 95))
        cvar_99         = float(np.percentile(max_dd, 99))
        cb_prob         = float(np.mean(max_dd > 15.0) * 100)  # 15% circuit breaker
        median_final    = float(np.median(equity[:, -1]))
        final_rets      = (equity[:, -1] - initial_equity) / initial_equity * 100
        prob_profit     = float(np.mean(final_rets > 0) * 100)
        worst_1pct      = float(np.percentile(final_rets, 1))
        best_1pct       = float(np.percentile(final_rets, 99))

        # Survival rates (equity never drops below 50% / 70% of start)
        survive_50  = float(np.mean(equity.min(axis=1) > initial_equity * 0.50) * 100)
        survive_70  = float(np.mean(equity.min(axis=1) > initial_equity * 0.70) * 100)

        # ── Parameter stability test ──────────────────────────────────
        stability   = self._stability_test(returns, win_rate, avg_win, avg_loss)

        # ── Pass/Fail criteria ────────────────────────────────────────
        passed_tests = []
        failed_tests = []
        (passed_tests if avg_max_dd < 12    else failed_tests).append(f"Avg DD {avg_max_dd:.1f}% < 12%")
        (passed_tests if cvar_95   < 20     else failed_tests).append(f"CVaR95 {cvar_95:.1f}% < 20%")
        (passed_tests if cb_prob   < 10     else failed_tests).append(f"CB prob {cb_prob:.1f}% < 10%")
        (passed_tests if prob_profit > 55   else failed_tests).append(f"Profit prob {prob_profit:.1f}% > 55%")
        (passed_tests if survive_70  > 80   else failed_tests).append(f"Survive 70% equity: {survive_70:.1f}% of paths")
        (passed_tests if stability["stable"] else failed_tests).append("Parameter stability")

        all_passed   = len(failed_tests) == 0
        recommendation = (
            "VALIDATED — system may proceed to testnet trading"
            if all_passed else
            f"NOT VALIDATED — {len(failed_tests)} criteria failed. "
            "Fix issues before live deployment.")

        result = {
            "status":           "complete",
            "n_trades":         len(closed),
            "n_simulations":    self.N_PATHS,
            "win_rate":         round(win_rate * 100, 1),
            "avg_win_pct":      round(avg_win, 2),
            "avg_loss_pct":     round(avg_loss, 2),
            "avg_max_drawdown": round(avg_max_dd, 2),
            "cvar_95":          round(cvar_95, 2),
            "cvar_99":          round(cvar_99, 2),
            "circuit_breaker_prob": round(cb_prob, 2),
            "prob_profitable":  round(prob_profit, 1),
            "worst_1pct_return":round(worst_1pct,  2),
            "best_1pct_return": round(best_1pct,   2),
            "median_final_equity": round(median_final, 2),
            "survive_50pct":    round(survive_50, 1),
            "survive_70pct":    round(survive_70, 1),
            "stability":        stability,
            "passed_tests":     passed_tests,
            "failed_tests":     failed_tests,
            "all_passed":       all_passed,
            "recommendation":   recommendation,
        }

        self._print_report(result)
        self._save(result)
        return result

    def _stability_test(self, returns: np.ndarray,
                         win_rate: float, avg_win: float,
                         avg_loss: float) -> dict:
        """
        Parameter stability: vary win_rate ±10%, check if performance holds.
        If small changes collapse results → system is fragile (overfit).
        """
        if len(returns) < 20:
            return {"stable": True, "status": "insufficient_data"}

        baseline_exp  = win_rate * avg_win + (1 - win_rate) * avg_loss
        results       = []

        for wr_delta in [-0.10, -0.05, 0.05, 0.10]:
            wr_new  = float(np.clip(win_rate + wr_delta, 0.01, 0.99))
            wins    = np.random.binomial(1, wr_new, size=(1000, 50))
            rets    = np.where(wins, avg_win / 100, avg_loss / 100)
            eq      = np.cumprod(1 + rets, axis=1)
            median_r= float(np.median(eq[:, -1] - 1) * 100)
            results.append({"wr_delta": wr_delta, "median_return": round(median_r, 2)})

        returns_list  = [r["median_return"] for r in results]
        stable        = all(r > -15.0 for r in returns_list)   # no result worse than -15%

        return {
            "stable":            stable,
            "baseline_expectancy": round(baseline_exp, 4),
            "sensitivity":       results,
            "verdict": ("STABLE — performance survives ±10% parameter variation"
                        if stable else
                        "FRAGILE — performance collapses with small changes (may be overfit)"),
        }

    def _print_report(self, r: dict):
        sep = "=" * 60
        print(f"\n{sep}")
        print(f"  QUANTEX MONTE CARLO STRESS REPORT")
        print(f"  {r['n_simulations']:,} simulations from {r['n_trades']} real trades")
        print(sep)
        print(f"  Win Rate:              {r['win_rate']:.1f}%")
        print(f"  Avg Max Drawdown:      {r['avg_max_drawdown']:.2f}%")
        print(f"  95% CVaR Drawdown:     {r['cvar_95']:.2f}%")
        print(f"  99% CVaR Drawdown:     {r['cvar_99']:.2f}%")
        print(f"  Circuit Breaker Prob:  {r['circuit_breaker_prob']:.2f}%")
        print(f"  Probability Profitable:{r['prob_profitable']:.1f}%")
        print(f"  Worst 1% Return:       {r['worst_1pct_return']:.2f}%")
        print(f"  Survive 70% equity:    {r['survive_70pct']:.1f}% of paths")
        print(sep)
        print(f"  STABILITY:  {r['stability']['verdict']}")
        print(sep)
        passed = len(r["passed_tests"])
        total  = passed + len(r["failed_tests"])
        print(f"  TESTS PASSED:  {passed}/{total}")
        for t in r["passed_tests"]: print(f"    OK  {t}")
        for t in r["failed_tests"]: print(f"    FAIL  {t}")
        print(sep)
        print(f"  RECOMMENDATION: {r['recommendation']}")
        print(f"{sep}\n")

    def _save(self, result: dict):
        try:
            with open("brain_data/montecarlo_result.json", "w") as f:
                json.dump(result, f, indent=2, default=str)
        except OSError: pass


# ═══════════════════════════════════════════════════════════════════════

# ═══════════════════════════════════════════════════════════════════════
# PHASE D — 9 INSTITUTIONAL-GRADE PROTECTION & INTELLIGENCE ENGINES
# DataIntegrityEngine · ModelRegistryManager · ShadowValidationEngine
# MarketDriftEngine · AdaptiveEnsembleWeightManager
# NewsEventShield · CrossAssetIntelligence
# MicrostructureEngineV2 · InstitutionalAnalyticsDashboard
# ═══════════════════════════════════════════════════════════════════════

# ═══════════════════════════════════════════════════════════════════════
# §D7  DATA INTEGRITY ENGINE
#      Validates every incoming data batch BEFORE any model sees it
#      Foundation safety layer — runs first, protects everything downstream
# ═══════════════════════════════════════════════════════════════════════
class DataIntegrityEngine:
    """
    No engine downstream verifies its input data is clean.
    This engine checks every incoming OHLCV batch for:
      - Missing candles (gaps in the expected timestamp sequence)
      - Duplicate candles (same timestamp appearing twice)
      - Timestamp irregularities (out of order, wrong interval)
      - Volume anomalies (zero volume, impossible spikes vs rolling median)
      - Price anomalies (high < low, negative prices, zero-range candles
        that aren't expected from the exchange)

    Runs BEFORE FeatureEngine.build(). If data fails critical checks,
    the candle is either dropped, interpolated (gaps only), or the
    whole batch is rejected and a fresh fetch is requested.
    """

    MAX_VOLUME_SPIKE_MULT = 50.0   # volume > 50x rolling median = anomaly
    MAX_GAP_TOLERANCE     = 2      # allow up to 2 missing candles before flag

    # RS-1.1 Phase 6: derived from the canonical quantex_engine.TIMEFRAME_SECONDS
    # (module-level, defined near DataValidator) instead of an independently
    # hand-maintained literal. Values are identical to before this phase --
    # verified: TIMEFRAME_SECONDS[tf] // 60 == the prior hardcoded values for
    # all 7 keys. Same unit (minutes), same interface, same fallback-on-miss
    # behavior at every caller.
    TF_MINUTES = {k: v // 60 for k, v in TIMEFRAME_SECONDS.items()}

    def __init__(self):
        self._issues_log: List[dict] = []
        self._path = state_path("logs/data_integrity.jsonl")
        os.makedirs(os.path.dirname(os.path.abspath(self._path)) or "logs", exist_ok=True)

    def validate(self, df: pd.DataFrame, timeframe: str = "1h") -> dict:
        """
        Full validation pass. Returns:
          clean_df       : DataFrame with issues fixed where possible
          issues_found   : list of issue descriptions
          severity       : "clean" | "minor" | "major" | "critical"
          rows_dropped   : int
          rows_fixed     : int
        """
        if df is None or len(df) == 0:
            return {"clean_df": df, "issues_found": ["empty_dataframe"],
                    "severity": "critical", "rows_dropped": 0, "rows_fixed": 0}

        # Phase 7 fix (final remediation pass): previously an unguarded
        # KeyError if any required OHLC column was missing (e.g. a
        # partial/malformed exchange response upstream) -- found via
        # direct adversarial testing, not in the original review. A
        # missing required column means this data cannot be validated
        # at all, so it is now treated the same as an empty dataframe:
        # critical, nothing downstream should see it.
        required_cols = {"open", "high", "low", "close"}
        missing_cols = required_cols - set(df.columns)
        if missing_cols:
            return {"clean_df": df, "issues_found": [f"missing required column(s): {sorted(missing_cols)}"],
                    "severity": "critical", "rows_dropped": 0, "rows_fixed": 0}

        issues       = []
        rows_dropped = 0
        rows_fixed   = 0
        work         = df.copy()

        # ── 1. Price sanity (high >= low, no negative/zero/NaN/inf prices) ──
        # Phase 7 fix: the original mask only ever checked "<=0", and in
        # pandas any comparison against NaN evaluates to False -- so a
        # NaN close/open/high/low silently passed this check entirely
        # and would have flowed downstream into strategy/execution
        # logic completely undetected (confirmed via direct adversarial
        # testing: a NaN close previously came back severity="clean",
        # zero issues found). isna() and an explicit finite check now
        # catch both NaN and +/-inf explicitly, rather than relying on
        # a numeric comparison that silently no-ops on either.
        price_cols = work[["open", "high", "low", "close"]]
        bad_price = (
            (work["high"] < work["low"]) |
            (work["close"] <= 0) | (work["open"] <= 0) |
            (work["high"]  <= 0) | (work["low"]  <= 0) |
            price_cols.isna().any(axis=1) |
            ~np.isfinite(price_cols.to_numpy(dtype=float, na_value=0.0)).all(axis=1)
        )
        n_bad_price = int(bad_price.sum())
        if n_bad_price > 0:
            issues.append(f"{n_bad_price} candles with invalid price (high<low, <=0, NaN, or infinite)")
            work = work[~bad_price]
            rows_dropped += n_bad_price

        if len(work) == 0:
            return {"clean_df": work, "issues_found": issues,
                    "severity": "critical", "rows_dropped": rows_dropped, "rows_fixed": 0}

        # ── 2. Duplicate timestamps ──────────────────────────────────
        if isinstance(work.index, pd.DatetimeIndex):
            dupes = work.index.duplicated(keep="last")
            n_dupes = int(dupes.sum())
            if n_dupes > 0:
                issues.append(f"{n_dupes} duplicate timestamps removed")
                work = work[~dupes]
                rows_dropped += n_dupes

        # ── 3. Timestamp ordering ────────────────────────────────────
        if isinstance(work.index, pd.DatetimeIndex) and not work.index.is_monotonic_increasing:
            issues.append("Timestamps out of order — sorted")
            work = work.sort_index()
            rows_fixed += 1

        # ── 4. Gap detection (missing candles) ───────────────────────
        gaps_found = 0
        if isinstance(work.index, pd.DatetimeIndex) and len(work) > 2:
            tf_min = self.TF_MINUTES.get(timeframe, 60)
            expected_delta = pd.Timedelta(minutes=tf_min)
            actual_deltas  = work.index.to_series().diff().dropna()
            gap_mask       = actual_deltas > expected_delta * (self.MAX_GAP_TOLERANCE + 1)
            gaps_found     = int(gap_mask.sum())
            if gaps_found > 0:
                issues.append(f"{gaps_found} timestamp gaps detected "
                              f"(missing candles, expected {tf_min}m intervals)")

        # ── 5. Volume anomalies ──────────────────────────────────────
        if "volume" in work.columns and len(work) >= 20:
            roll_median = work["volume"].rolling(20, min_periods=5).median()
            spike_mask  = work["volume"] > (roll_median * self.MAX_VOLUME_SPIKE_MULT)
            n_spikes    = int(spike_mask.fillna(False).sum())
            if n_spikes > 0:
                issues.append(f"{n_spikes} extreme volume spikes (>{self.MAX_VOLUME_SPIKE_MULT:.0f}x median) — flagged, not removed")
            zero_vol = int((work["volume"] <= 0).sum())
            if zero_vol > 0:
                issues.append(f"{zero_vol} candles with zero volume")

        # ── 6. Zero-range candles (suspicious, exchange glitch) ───────
        zero_range = int(((work["high"] == work["low"]) &
                          (work["open"] == work["close"])).sum())
        if zero_range > len(work) * 0.05:   # more than 5% is suspicious
            issues.append(f"{zero_range} zero-range candles ({zero_range/len(work)*100:.1f}% of batch) — possible feed issue")

        # ── Severity classification ──────────────────────────────────
        if n_bad_price > 0 or len(work) < len(df) * 0.5:
            severity = "critical"
        elif gaps_found > 3 or n_bad_price > 0:
            severity = "major"
        elif issues:
            severity = "minor"
        else:
            severity = "clean"

        if issues:
            self._log_issue(severity, issues, len(df), len(work))

        return {
            "clean_df":     work,
            "issues_found": issues,
            "severity":     severity,
            "rows_dropped": rows_dropped,
            "rows_fixed":   rows_fixed,
            "original_rows":len(df),
            "final_rows":   len(work),
        }

    def _log_issue(self, severity: str, issues: List[str],
                    orig_n: int, final_n: int):
        entry = {"ts": datetime.utcnow().isoformat(), "severity": severity,
                 "issues": issues, "original_rows": orig_n, "final_rows": final_n}
        self._issues_log.append(entry)
        if len(self._issues_log) > 200:
            self._issues_log = self._issues_log[-200:]
        try:
            append_jsonl_bounded(self._path, entry)
        except OSError: pass
        if severity in ("major", "critical"):
            log.warning(f"DataIntegrity [{severity}]: {'; '.join(issues)}")

    def status(self) -> dict:
        recent = self._issues_log[-10:]
        return {"total_issues_logged": len(self._issues_log),
                "recent_severities": [r["severity"] for r in recent]}


# ═══════════════════════════════════════════════════════════════════════
# §D8  MODEL REGISTRY MANAGER
#      Versioned model history with full metric snapshots and rollback
#      Standard MLOps practice — never silently overwrite a working model
# ═══════════════════════════════════════════════════════════════════════
class ModelRegistryManager:
    """
    Every retrain currently overwrites the previous model with no history.
    This engine maintains a versioned registry:

      version_id, training_date, metrics (accuracy/Sharpe/drift),
      file_paths, promoted (bool), notes

    Supports rollback to any previous version if a new retrain
    produces objectively worse results (used by ShadowValidationEngine).

    Storage: brain_data/model_registry.json (metadata)
             models/registry/v{N}_*.pkl    (actual model files)
    """

    MAX_VERSIONS_KEPT = 10

    def __init__(self, model_dir: str = "models"):
        model_dir        = state_path(model_dir)
        self.model_dir   = model_dir
        self.registry_dir= os.path.join(model_dir, "registry")
        self._versions:  List[dict] = []
        self._current_version: int = 0
        self._path       = state_path("brain_data/model_registry.json")
        os.makedirs(self.registry_dir, exist_ok=True)
        os.makedirs(os.path.dirname(os.path.abspath(self._path)) or "brain_data", exist_ok=True)
        self._load()

    def register(self, metrics: dict, notes: str = "") -> int:
        """
        Register a newly trained model version.
        Returns the new version_id.
        Caller is responsible for actually saving model files
        (this just tracks metadata + provides version numbering).
        """
        self._current_version += 1
        v_id = self._current_version

        entry = {
            "version_id":    v_id,
            "trained_at":    datetime.utcnow().isoformat(),
            "metrics":       metrics,
            "notes":         notes,
            "promoted":      False,
            "rolled_back":   False,
        }
        self._versions.append(entry)
        if len(self._versions) > self.MAX_VERSIONS_KEPT:
            old = self._versions.pop(0)
            self._cleanup_files(old["version_id"])
        self._save()
        log.info(f"ModelRegistry: registered v{v_id} | metrics={metrics}")
        return v_id

    def promote(self, version_id: int, reason: str = "") -> bool:
        """Mark a version as the active production model (only if valid & exists, QX-12)."""
        target = next((v for v in self._versions if v.get("version_id") == version_id), None)
        if target is None:
            log.warning(f"ModelRegistry: refuse promote — unknown version_id={version_id}")
            return False
        metrics = target.get("metrics")
        if not isinstance(metrics, dict):
            log.warning(f"ModelRegistry: refuse promote v{version_id} — missing metrics")
            return False
        if metrics.get("valid") is False or metrics.get("status") in ("error", "failed", "invalid"):
            log.warning(f"ModelRegistry: refuse promote v{version_id} — invalid metrics ({metrics})")
            return False
        for metric_key in ("holdout_accuracy", "fold_cv_accuracy", "accuracy", "sharpe"):
            if metric_key in metrics and metrics[metric_key] is not None:
                if not is_valid_finite_number(metrics[metric_key]):
                    log.warning(f"ModelRegistry: refuse promote v{version_id} — non-finite {metric_key}")
                    return False
                if metric_key != "sharpe" and float(metrics[metric_key]) <= 0.0:
                    log.warning(f"ModelRegistry: refuse promote v{version_id} — non-positive {metric_key}={metrics[metric_key]}")
                    return False
        for v in self._versions:
            v["promoted"] = (v["version_id"] == version_id)
        self._save()
        log.info(f"ModelRegistry: v{version_id} PROMOTED to production. {reason}")
        return True

    def rollback(self, to_version: Optional[int] = None) -> Optional[dict]:
        """
        Roll back to a specific version, or the most recent promoted
        version before the current one if not specified.
        Returns the version entry to restore, or None if unavailable.
        """
        if to_version is not None:
            target = next((v for v in self._versions
                          if v["version_id"] == to_version), None)
        else:
            promoted = [v for v in self._versions if v["promoted"]]
            target   = promoted[-2] if len(promoted) >= 2 else None

        if target is None:
            log.warning("ModelRegistry: no valid version to roll back to")
            return None

        target["rolled_back"] = False  # this becomes the new active
        for v in self._versions:
            v["promoted"] = (v["version_id"] == target["version_id"])
        self._save()
        log.warning(f"ModelRegistry: ROLLED BACK to v{target['version_id']} "
                    f"(trained {target['trained_at'][:16]})")
        return target

    def current_version(self) -> Optional[dict]:
        promoted = [v for v in self._versions if v["promoted"]]
        return promoted[-1] if promoted else (self._versions[-1] if self._versions else None)

    def history(self, n: int = 5) -> List[dict]:
        return self._versions[-n:]

    def compare(self, v1_id: int, v2_id: int) -> dict:
        """Compare metrics between two versions."""
        v1 = next((v for v in self._versions if v["version_id"] == v1_id), None)
        v2 = next((v for v in self._versions if v["version_id"] == v2_id), None)
        if not v1 or not v2:
            return {"error": "version not found"}
        m1, m2 = v1.get("metrics", {}), v2.get("metrics", {})
        diff = {}
        for k in set(list(m1.keys()) + list(m2.keys())):
            try:
                diff[k] = round(float(m2.get(k, 0)) - float(m1.get(k, 0)), 4)
            except (TypeError, ValueError):
                continue
        return {"v1": v1_id, "v2": v2_id, "metric_diff": diff,
                "v2_better": sum(1 for d in diff.values() if d > 0) >
                             sum(1 for d in diff.values() if d < 0)}

    def status(self) -> dict:
        cur = self.current_version()
        return {
            "total_versions":  len(self._versions),
            "current_version": cur["version_id"] if cur else None,
            "current_metrics": cur.get("metrics", {}) if cur else {},
            "current_trained": cur.get("trained_at", "")[:16] if cur else "—",
        }

    def _cleanup_files(self, version_id: int):
        try:
            for f in os.listdir(self.registry_dir):
                if f.startswith(f"v{version_id}_"):
                    os.remove(os.path.join(self.registry_dir, f))
        except OSError: pass

    # ── Phase E+ : real model snapshots for old-vs-new comparison ────
    def save_snapshot(self, version_id: int, model_obj: Any) -> bool:
        """
        Persist the ACTUAL trained model object (e.g. a MetaModel
        instance) for this version — not just its metrics. This is
        what makes genuine "replay with old model vs current model"
        comparison possible, rather than only comparing logged metrics.
        """
        if not JOBLIB_OK:
            log.warning("ModelRegistry: joblib unavailable — cannot save snapshot")
            return False
        try:
            path = os.path.join(self.registry_dir, f"v{version_id}_snapshot.pkl")
            joblib.dump(model_obj, path)
            log.info(f"ModelRegistry: snapshot saved for v{version_id}")
            return True
        except Exception as exc:
            log.warning(f"ModelRegistry save_snapshot v{version_id}: {exc}")
            return False

    def load_snapshot(self, version_id: int) -> Optional[Any]:
        """Load a previously saved model snapshot, or None if unavailable."""
        path = os.path.join(self.registry_dir, f"v{version_id}_snapshot.pkl")
        if not (JOBLIB_OK and os.path.exists(path)):
            return None
        try:
            return joblib.load(path)
        except Exception as exc:
            log.warning(f"ModelRegistry load_snapshot v{version_id}: {exc}")
            return None

    def has_snapshot(self, version_id: int) -> bool:
        path = os.path.join(self.registry_dir, f"v{version_id}_snapshot.pkl")
        return os.path.exists(path)

    def _save(self):
        try:
            atomic_write_json(self._path, {
                "versions": self._versions,
                "current_version": self._current_version,
            }, indent=2, allow_nan=False)
        except Exception:
            pass

    def _load(self):
        try:
            if os.path.exists(self._path):
                with open(self._path) as f: d = json.load(f)
                self._versions        = d.get("versions", [])
                self._current_version = int(d.get("current_version", 0))
                log.info(f"ModelRegistry loaded | {len(self._versions)} versions")
        except Exception as _load_exc:
            log.debug(f"ModelRegistryManager: failed to load persisted state ({_load_exc}); continuing with defaults")


# ═══════════════════════════════════════════════════════════════════════
# §D9  SHADOW VALIDATION ENGINE
#      The most important Phase D addition.
#      New models run silently alongside production before being trusted.
# ═══════════════════════════════════════════════════════════════════════
class ShadowValidationEngine:
    """
    Solves the silent risk in OnlineLearningManager: a retrained model
    could be objectively WORSE and nobody would know until losses pile up.

    How it works:
      1. When OnlineLearningManager retrains, the new model enters "shadow mode"
      2. For TRIAL_CANDLES candles, shadow model predicts alongside production
         but NEVER executes trades — pure observation
      3. After trial period, compare: win rate, drawdown, confidence calibration
      4. Promote shadow → production ONLY if it genuinely outperforms
         (or is at least not worse, within tolerance)
      5. If shadow underperforms, it is discarded and production continues
         unchanged — ModelRegistryManager keeps the production version safe

    This directly addresses: "online learning could silently make things
    worse" — now it cannot, because nothing new goes live unvalidated.
    """

    TRIAL_CANDLES         = 50
    MIN_TRIAL_FOR_DECISION= 20    # minimum candles before any decision
    OUTPERFORM_MARGIN     = 0.02  # shadow must beat production by 2%+ to promote

    def __init__(self):
        self._shadow_active   = False
        self._trial_count     = 0
        self._shadow_preds:   List[dict] = []
        self._production_preds: List[dict] = []
        self._shadow_model_ref = None    # opaque reference, set by caller
        self._path = state_path("brain_data/shadow_validation.json")
        os.makedirs(os.path.dirname(os.path.abspath(self._path)) or "brain_data", exist_ok=True)
        self._load()

    def start_trial(self, shadow_model_ref: Any = None):
        """Begin a new shadow validation trial."""
        self._shadow_active    = True
        self._trial_count      = 0
        self._shadow_preds     = []
        self._production_preds = []
        self._shadow_model_ref = shadow_model_ref
        log.info(f"ShadowValidation: trial started ({self.TRIAL_CANDLES} candles)")
        self._save()

    def record_candle(self, shadow_direction: int, shadow_prob: float,
                       production_direction: int, production_prob: float,
                       actual_outcome: Optional[int] = None):
        """
        Call every candle during a trial.
        actual_outcome: 1 if next candle moved up, 0 if down (for accuracy
        scoring), None if not yet known (filled in later via update_outcome).
        """
        if not self._shadow_active:
            return

        self._trial_count += 1
        self._shadow_preds.append({
            "direction": shadow_direction, "prob": shadow_prob,
            "outcome": actual_outcome})
        self._production_preds.append({
            "direction": production_direction, "prob": production_prob,
            "outcome": actual_outcome})

        if len(self._shadow_preds) > self.TRIAL_CANDLES:
            self._shadow_preds     = self._shadow_preds[-self.TRIAL_CANDLES:]
            self._production_preds = self._production_preds[-self.TRIAL_CANDLES:]
        self._save()

    def update_last_outcome(self, actual_outcome: int):
        """Backfill the outcome for the most recent candle once known."""
        if self._shadow_preds:
            self._shadow_preds[-1]["outcome"]     = actual_outcome
        if self._production_preds:
            self._production_preds[-1]["outcome"] = actual_outcome
        self._save()

    def is_trial_complete(self) -> bool:
        return self._shadow_active and self._trial_count >= self.TRIAL_CANDLES

    def evaluate(self) -> dict:
        """
        Compare shadow vs production performance.
        Returns decision: promote shadow, keep production, or inconclusive.
        """
        labeled_shadow = [p for p in self._shadow_preds     if p["outcome"] is not None]
        labeled_prod   = [p for p in self._production_preds if p["outcome"] is not None]

        if len(labeled_shadow) < self.MIN_TRIAL_FOR_DECISION:
            return {
                "decision": "inconclusive",
                "reason": f"Only {len(labeled_shadow)}/{self.MIN_TRIAL_FOR_DECISION} labeled candles",
                "shadow_acc": None, "production_acc": None,
            }

        def _acc(preds):
            correct = sum(1 for p in preds
                         if (p["direction"] == 1 and p["outcome"] == 1) or
                            (p["direction"] == -1 and p["outcome"] == 0))
            directional = [p for p in preds if p["direction"] != 0]
            return correct / max(len(directional), 1) if directional else 0.0

        def _calibration_error(preds):
            if not preds: return 1.0
            probs = np.array([p["prob"] for p in preds])
            outs  = np.array([p["outcome"] for p in preds])
            return float(np.mean(np.abs(probs - outs)))

        shadow_acc   = _acc(labeled_shadow)
        prod_acc     = _acc(labeled_prod)
        shadow_cal   = _calibration_error(labeled_shadow)
        prod_cal     = _calibration_error(labeled_prod)

        acc_improvement = shadow_acc - prod_acc
        cal_improvement = prod_cal - shadow_cal   # lower error = better, so flip sign

        composite_improvement = acc_improvement * 0.7 + cal_improvement * 0.3

        if composite_improvement >= self.OUTPERFORM_MARGIN:
            decision = "promote_shadow"
            reason   = (f"Shadow outperforms by {composite_improvement:+.1%} "
                       f"(acc {shadow_acc:.1%} vs {prod_acc:.1%})")
        elif composite_improvement <= -self.OUTPERFORM_MARGIN:
            decision = "keep_production"
            reason   = (f"Shadow underperforms by {composite_improvement:+.1%} "
                       f"— discarding shadow model")
        else:
            decision = "keep_production"
            reason   = (f"No significant difference ({composite_improvement:+.1%}) "
                       f"— keeping production (safer default)")

        result = {
            "decision":       decision,
            "reason":         reason,
            "shadow_acc":     round(shadow_acc, 4),
            "production_acc": round(prod_acc,   4),
            "shadow_calibration_error":     round(shadow_cal, 4),
            "production_calibration_error": round(prod_cal,   4),
            "composite_improvement": round(composite_improvement, 4),
            "n_labeled":      len(labeled_shadow),
        }

        log.info(f"ShadowValidation evaluate: {decision} | {reason}")
        self._shadow_active = False   # trial concluded
        self._save()
        return result

    def status(self) -> dict:
        return {
            "trial_active":   self._shadow_active,
            "trial_progress": f"{self._trial_count}/{self.TRIAL_CANDLES}",
            "labeled_count":  len([p for p in self._shadow_preds if p["outcome"] is not None]),
        }

    def _save(self):
        try:
            with open(self._path, "w") as f:
                json.dump({
                    "shadow_active": self._shadow_active,
                    "trial_count":   self._trial_count,
                    "shadow_preds":  self._shadow_preds[-self.TRIAL_CANDLES:],
                    "production_preds": self._production_preds[-self.TRIAL_CANDLES:],
                }, f, default=str)
        except OSError: pass

    def _load(self):
        try:
            if os.path.exists(self._path):
                with open(self._path) as f: d = json.load(f)
                self._shadow_active    = bool(d.get("shadow_active", False))
                self._trial_count      = int(d.get("trial_count",  0))
                self._shadow_preds     = d.get("shadow_preds",     [])
                self._production_preds = d.get("production_preds",[])
        except Exception as _load_exc:
            log.debug(f"ShadowValidationEngine: failed to load persisted state ({_load_exc}); continuing with defaults")


# ═══════════════════════════════════════════════════════════════════════
# §D1  MARKET DRIFT ENGINE
#      3-method drift detection: PSI + Jensen-Shannon Distance + KL Divergence
#      PSI alone misses nonlinear distribution shape changes — three
#      independent methods voting removes single-method blind spots.
# ═══════════════════════════════════════════════════════════════════════
class MarketDriftEngine:
    """
    Detects when the live market's feature distributions have genuinely
    diverged from what the model was trained on — i.e. the model may
    now be silently wrong even though nothing crashed.

    Three independent statistical tests per feature:
      PSI (Population Stability Index) — standard industry drift metric,
        but can miss shape changes (bimodal→unimodal) at matched variance.
      Jensen-Shannon Distance — bounded [0,1], symmetric, catches shape
        changes PSI misses.
      KL Divergence — sensitive to tail changes, catches rare-event drift.

    A feature is flagged "severe drift" only if at least 2 of 3 methods
    agree it has drifted significantly. The model is auto-frozen only if
    3+ features show severe drift AND all three methods agree on at
    least one of them — this triple-redundancy avoids false-positive
    freezes from noisy single-feature flukes.
    """

    PSI_BINS           = 10
    PSI_SEVERE         = 0.25
    PSI_MODERATE       = 0.10
    JS_SEVERE          = 0.15   # Jensen-Shannon distance is bounded [0,1]
    JS_MODERATE        = 0.08
    KL_SEVERE          = 0.50
    KL_MODERATE        = 0.20
    MIN_SEVERE_FEATURES_FOR_FREEZE = 3

    def __init__(self):
        self._baseline:  Dict[str, np.ndarray] = {}
        self._baseline_set_at: Optional[str]   = None
        self._history:    List[dict] = []
        self._frozen      = False
        self._freeze_reason = ""
        self._path = state_path("brain_data/market_drift.json")
        os.makedirs(os.path.dirname(os.path.abspath(self._path)) or "brain_data", exist_ok=True)
        self._load()

    def set_baseline(self, df: pd.DataFrame, feature_cols: List[str]):
        """Call once after training — establishes the 'normal' distribution."""
        self._baseline = {}
        for col in feature_cols:
            if col in df.columns:
                vals = df[col].dropna().values
                if len(vals) >= 30:
                    self._baseline[col] = vals
        self._baseline_set_at = datetime.utcnow().isoformat()
        self._save()
        log.info(f"MarketDrift: baseline set on {len(self._baseline)} features")

    # ── 3 statistical methods ─────────────────────────────────────────

    def _psi(self, baseline: np.ndarray, current: np.ndarray) -> float:
        try:
            edges = np.histogram_bin_edges(baseline, bins=self.PSI_BINS)
            b_hist, _ = np.histogram(baseline, bins=edges)
            c_hist, _ = np.histogram(current,  bins=edges)
            b_pct = np.clip(b_hist / max(b_hist.sum(), 1), 1e-4, 1.0)
            c_pct = np.clip(c_hist / max(c_hist.sum(), 1), 1e-4, 1.0)
            return float(np.sum((c_pct - b_pct) * np.log(c_pct / b_pct)))
        except Exception:
            return 0.0

    def _js_distance(self, baseline: np.ndarray, current: np.ndarray) -> float:
        try:
            edges = np.histogram_bin_edges(
                np.concatenate([baseline, current]), bins=self.PSI_BINS)
            b_hist, _ = np.histogram(baseline, bins=edges)
            c_hist, _ = np.histogram(current,  bins=edges)
            p = np.clip(b_hist / max(b_hist.sum(), 1), 1e-9, 1.0)
            q = np.clip(c_hist / max(c_hist.sum(), 1), 1e-9, 1.0)
            m = 0.5 * (p + q)
            kl_pm = np.sum(p * np.log(p / m))
            kl_qm = np.sum(q * np.log(q / m))
            jsd   = 0.5 * kl_pm + 0.5 * kl_qm
            return float(np.sqrt(max(jsd, 0.0)))   # JS distance = sqrt(JS divergence)
        except Exception:
            return 0.0

    def _kl_divergence(self, baseline: np.ndarray, current: np.ndarray) -> float:
        try:
            edges = np.histogram_bin_edges(
                np.concatenate([baseline, current]), bins=self.PSI_BINS)
            b_hist, _ = np.histogram(baseline, bins=edges)
            c_hist, _ = np.histogram(current,  bins=edges)
            p = np.clip(c_hist / max(c_hist.sum(), 1), 1e-9, 1.0)   # current
            q = np.clip(b_hist / max(b_hist.sum(), 1), 1e-9, 1.0)   # baseline
            return float(np.sum(p * np.log(p / q)))
        except Exception:
            return 0.0

    def check_drift(self, df: pd.DataFrame, feature_cols: List[str],
                    lookback: int = 100) -> dict:
        """
        Run all 3 methods on recent data vs baseline.
        Returns full report + freeze recommendation.
        """
        if not self._baseline:
            return {"status": "no_baseline", "should_freeze": False,
                    "features": {}, "severe_count": 0}

        recent = df.tail(lookback)
        feature_reports = {}
        severe_features  = []

        for col in feature_cols:
            if col not in self._baseline or col not in recent.columns:
                continue
            cur_vals = recent[col].dropna().values
            if len(cur_vals) < 20:
                continue

            base_vals = self._baseline[col]
            psi  = self._psi(base_vals, cur_vals)
            jsd  = self._js_distance(base_vals, cur_vals)
            kl   = self._kl_divergence(base_vals, cur_vals)

            psi_severe = psi > self.PSI_SEVERE
            jsd_severe = jsd > self.JS_SEVERE
            kl_severe  = kl  > self.KL_SEVERE
            votes      = sum([psi_severe, jsd_severe, kl_severe])

            psi_mod = psi > self.PSI_MODERATE
            jsd_mod = jsd > self.JS_MODERATE
            kl_mod  = kl  > self.KL_MODERATE
            mod_votes = sum([psi_mod, jsd_mod, kl_mod])

            is_severe   = votes   >= 2   # 2-of-3 agreement required
            is_moderate = mod_votes >= 2 and not is_severe

            feature_reports[col] = {
                "psi": round(psi, 4), "js_distance": round(jsd, 4),
                "kl_divergence": round(kl, 4),
                "severe": is_severe, "moderate": is_moderate,
                "votes_severe": votes,
            }
            if is_severe:
                severe_features.append(col)

        # Freeze decision: needs MIN_SEVERE_FEATURES_FOR_FREEZE features
        # AND each of those features needs all 3 methods agreeing (unanimous)
        unanimous_severe = [
            f for f in severe_features
            if feature_reports[f]["votes_severe"] == 3
        ]
        should_freeze = len(unanimous_severe) >= self.MIN_SEVERE_FEATURES_FOR_FREEZE

        result = {
            "status":           "complete",
            "checked_at":       datetime.utcnow().isoformat(),
            "n_features_checked": len(feature_reports),
            "severe_count":      len(severe_features),
            "unanimous_severe_count": len(unanimous_severe),
            "severe_features":   severe_features,
            "unanimous_severe_features": unanimous_severe,
            "should_freeze":     should_freeze,
            "features":          feature_reports,
        }

        if should_freeze and not self._frozen:
            self._frozen = True
            self._freeze_reason = (
                f"{len(unanimous_severe)} features show unanimous severe drift "
                f"(PSI+JS+KL all agree): {unanimous_severe}")
            log.warning(f"MarketDrift: MODEL FROZEN — {self._freeze_reason}")
        elif not should_freeze and self._frozen:
            log.info("MarketDrift: drift subsided, freeze can be manually lifted")

        self._history.append({
            "ts": result["checked_at"], "severe_count": result["severe_count"],
            "should_freeze": should_freeze})
        if len(self._history) > 100:
            self._history = self._history[-100:]
        self._save()
        return result

    def is_frozen(self) -> bool:
        return self._frozen

    def unfreeze(self, reason: str = "manual"):
        self._frozen = False
        self._freeze_reason = ""
        log.info(f"MarketDrift: unfrozen ({reason})")
        self._save()

    def status(self) -> dict:
        return {"frozen": self._frozen, "freeze_reason": self._freeze_reason,
                "baseline_features": len(self._baseline),
                "baseline_set_at": self._baseline_set_at,
                "checks_run": len(self._history)}

    def _save(self):
        try:
            with open(self._path, "w") as f:
                json.dump({
                    "frozen": self._frozen, "freeze_reason": self._freeze_reason,
                    "baseline_set_at": self._baseline_set_at,
                    "baseline_features": list(self._baseline.keys()),
                    "history": self._history[-20:],
                }, f, indent=2, default=str)
            # Phase F fix: persist the actual baseline arrays, not just
            # their feature names. .npz (numpy compressed) handles
            # variable-length arrays per feature far more compactly and
            # reliably than JSON would.
            if self._baseline:
                np.savez_compressed(
                    self._path.replace(".json", "_arrays.npz"),
                    **{k: v for k, v in self._baseline.items()})
        except OSError as exc:
            log.warning(f"MarketDrift _save: {exc}")

    def _load(self):
        try:
            if os.path.exists(self._path):
                with open(self._path) as f: d = json.load(f)
                self._frozen        = bool(d.get("frozen", False))
                self._freeze_reason = str(d.get("freeze_reason", ""))
                self._baseline_set_at = d.get("baseline_set_at")
                self._history        = d.get("history", [])
                # Phase F fix: restore the actual baseline arrays from the
                # .npz sidecar so drift protection survives a restart
                # instead of silently resetting to "no baseline" until
                # the next full retrain.
                npz_path = self._path.replace(".json", "_arrays.npz")
                if os.path.exists(npz_path):
                    try:
                        loaded = np.load(npz_path)
                        self._baseline = {k: loaded[k] for k in loaded.files}
                        log.info(f"MarketDrift: baseline restored on restart "
                                f"({len(self._baseline)} features, "
                                f"set {self._baseline_set_at})")
                    except Exception as exc:
                        log.warning(f"MarketDrift: baseline_arrays load failed: {exc}")
        except Exception as exc:
            log.warning(f"MarketDrift _load: {exc}")


# ═══════════════════════════════════════════════════════════════════════
# §D2  ADAPTIVE ENSEMBLE WEIGHT MANAGER
#      Multi-factor weekly reweighting: 40% accuracy + 30% Sharpe +
#      20% drawdown + 10% calibration (not accuracy-only, which can mislead)
# ═══════════════════════════════════════════════════════════════════════
class AdaptiveEnsembleWeightManager:
    """
    EnsemblePredictionEngine already tracks rolling OOS accuracy per model,
    but accuracy alone can be misleading — a model can be "accurate" while
    producing terrible risk-adjusted returns (frequent small losses,
    occasional lucky big wins inflate accuracy without real edge).

    This manager computes a composite score per model:
      40% accuracy      — directional correctness
      30% Sharpe proxy  — risk-adjusted quality of that model's calls
      20% drawdown contribution — inverse: did this model's signals
                                   correlate with the worst drawdowns?
      10% calibration    — how well-calibrated is this model's confidence?

    Reweights weekly (configurable interval) using exponential decay
    toward the winning models — gradual shift, not winner-take-all,
    to avoid abrupt overfitting to a short lucky streak.
    """

    WEIGHTS = {"accuracy": 0.40, "sharpe": 0.30,
               "drawdown": 0.20, "calibration": 0.10}
    DECAY_RATE       = 0.30   # how fast weight shifts toward winners (0-1)
    REWEIGHT_DAYS    = 7
    MIN_SAMPLES      = 15     # min predictions per model before reweighting

    def __init__(self):
        self._model_history: Dict[str, List[dict]] = {}  # per-model prediction log
        self._last_reweight: Optional[str] = None
        self._current_weights: Dict[str, float] = {}
        self._path = state_path("brain_data/adaptive_weights.json")
        os.makedirs(os.path.dirname(os.path.abspath(self._path)) or "brain_data", exist_ok=True)
        self._load()

    def record_prediction(self, model_name: str, prob: float,
                          direction: int, outcome: Optional[int] = None,
                          pnl_pct: float = 0.0):
        """Call for every model's prediction, every candle."""
        if model_name not in self._model_history:
            self._model_history[model_name] = []
        self._model_history[model_name].append({
            "ts": datetime.utcnow().isoformat(), "prob": prob,
            "direction": direction, "outcome": outcome, "pnl_pct": pnl_pct})
        if len(self._model_history[model_name]) > 500:
            self._model_history[model_name] = self._model_history[model_name][-500:]

    def should_reweight(self) -> bool:
        if self._last_reweight is None:
            return True
        last = datetime.fromisoformat(self._last_reweight)
        return (datetime.utcnow() - last).days >= self.REWEIGHT_DAYS

    def compute_weights(self, current_weights: Dict[str, float]) -> dict:
        """
        Compute new multi-factor weights and blend with current via
        exponential decay. Returns new weight dict + score breakdown.
        """
        scores = {}
        for model_name, history in self._model_history.items():
            labeled = [h for h in history if h["outcome"] is not None]
            if len(labeled) < self.MIN_SAMPLES:
                scores[model_name] = None
                continue

            # ── Accuracy ──────────────────────────────────────────────
            correct = sum(1 for h in labeled
                         if (h["direction"] == 1 and h["outcome"] == 1) or
                            (h["direction"] == -1 and h["outcome"] == 0))
            directional = [h for h in labeled if h["direction"] != 0]
            accuracy = correct / max(len(directional), 1) if directional else 0.5

            # ── Sharpe proxy ──────────────────────────────────────────
            pnls = np.array([h["pnl_pct"] for h in labeled if h["pnl_pct"] != 0])
            if len(pnls) >= 5:
                sharpe = float(np.mean(pnls) / max(np.std(pnls), 1e-6))
                sharpe_norm = float(np.clip((sharpe + 2) / 4, 0, 1))  # normalize -2..2 -> 0..1
            else:
                sharpe_norm = 0.5

            # ── Drawdown contribution (inverse — lower is better) ──────
            if len(pnls) >= 5:
                cum    = np.cumprod(1 + pnls / 100)
                peak   = np.maximum.accumulate(cum)
                dd     = float(np.max((peak - cum) / np.maximum(peak, 1e-9)))
                dd_score = float(np.clip(1 - dd * 3, 0, 1))   # heavy penalty for DD
            else:
                dd_score = 0.5

            # ── Calibration ───────────────────────────────────────────
            probs = np.array([h["prob"]    for h in labeled])
            outs  = np.array([h["outcome"] for h in labeled])
            cal_error = float(np.mean(np.abs(probs - outs)))
            cal_score = float(np.clip(1 - cal_error * 2, 0, 1))

            composite = (self.WEIGHTS["accuracy"]    * accuracy +
                        self.WEIGHTS["sharpe"]       * sharpe_norm +
                        self.WEIGHTS["drawdown"]     * dd_score +
                        self.WEIGHTS["calibration"]  * cal_score)

            scores[model_name] = {
                "composite": round(composite, 4),
                "accuracy": round(accuracy, 3), "sharpe_norm": round(sharpe_norm, 3),
                "drawdown_score": round(dd_score, 3), "calibration_score": round(cal_score, 3),
                "n_samples": len(labeled),
            }

        valid_scores = {k: v["composite"] for k, v in scores.items() if v is not None}
        if not valid_scores:
            return {"status": "insufficient_data", "weights": current_weights, "scores": scores}

        total = sum(valid_scores.values())
        target_weights = ({k: v / total for k, v in valid_scores.items()}
                          if total > 0 else
                          {k: 1.0 / len(valid_scores) for k in valid_scores})

        # Exponential decay blend: gradual shift, not instant override
        new_weights = {}
        for model_name in current_weights:
            old_w = current_weights.get(model_name, 1.0 / max(len(current_weights), 1))
            new_w = target_weights.get(model_name, old_w)
            blended = old_w * (1 - self.DECAY_RATE) + new_w * self.DECAY_RATE
            new_weights[model_name] = blended

        # Renormalize
        total_new = sum(new_weights.values())
        if total_new > 0:
            new_weights = {k: v / total_new for k, v in new_weights.items()}

        self._current_weights = new_weights
        self._last_reweight    = datetime.utcnow().isoformat()
        self._save()

        log.info(f"AdaptiveWeights: reweighted | {new_weights}")
        return {"status": "reweighted", "weights": new_weights, "scores": scores,
                "reweighted_at": self._last_reweight}

    def status(self) -> dict:
        return {"last_reweight": self._last_reweight,
                "current_weights": {k: round(v, 3) for k, v in self._current_weights.items()},
                "models_tracked": list(self._model_history.keys()),
                "samples_per_model": {k: len(v) for k, v in self._model_history.items()}}

    def _save(self):
        try:
            with open(self._path, "w") as f:
                json.dump({
                    "last_reweight": self._last_reweight,
                    "current_weights": self._current_weights,
                    "model_history": {k: v[-100:] for k, v in self._model_history.items()},
                }, f, default=str)
        except OSError: pass

    def _load(self):
        try:
            if os.path.exists(self._path):
                with open(self._path) as f: d = json.load(f)
                self._last_reweight    = d.get("last_reweight")
                self._current_weights  = d.get("current_weights", {})
                self._model_history    = d.get("model_history",  {})
                log.info(f"AdaptiveWeights loaded | {len(self._model_history)} models tracked")
        except Exception as _load_exc:
            log.debug(f"AdaptiveEnsembleWeightManager: failed to load persisted state ({_load_exc}); continuing with defaults")


# ═══════════════════════════════════════════════════════════════════════
# §D3  NEWS EVENT SHIELD
#      3-tier severity blocking: Critical/Medium/Low
#      Free economic calendar — no paid API key needed
# ═══════════════════════════════════════════════════════════════════════
class NewsEventShield:
    """
    Blocks or de-risks trading around major economic events.
    Most bots die during news spikes — this directly addresses that.

    3-tier severity (more flexible than blanket blocking):
      CRITICAL (FOMC, CPI, NFP)      → block 15min before, 45min after
      MEDIUM   (GDP, Unemployment)   → block 10min before, 20min after
      LOW      (everything else)     → no block, reduce position size 50%

    Event sources (all free, no API key):
      1. Explicit JSON file (brain_data/news_events.json) — user-maintained
         list of confirmed upcoming dates from the Fed/BLS calendar.
      2. Heuristic generator — NFP is always first Friday of month (exact,
         calculable). FOMC/CPI dates need periodic manual update since
         they're announced ~1 year ahead but don't follow a fixed formula.

    This is honest about its limitation: without manual calendar updates
    or a paid calendar API, only NFP dates are guaranteed exact. The
    JSON override file is how the user keeps FOMC/CPI dates current.
    """

    CRITICAL_EVENTS = {"FOMC", "CPI", "NFP"}
    MEDIUM_EVENTS   = {"GDP", "UNEMPLOYMENT", "RATE_DECISION"}

    BLOCK_WINDOWS = {
        "CRITICAL": {"before_min": 15, "after_min": 45},
        "MEDIUM":   {"before_min": 10, "after_min": 20},
        "LOW":      {"before_min": 0,  "after_min": 0, "size_reduction": 0.50},
    }

    def __init__(self):
        self._events: List[dict] = []   # [{name, severity, datetime}]
        self._path = state_path("brain_data/news_events.json")
        os.makedirs(os.path.dirname(os.path.abspath(self._path)) or "brain_data", exist_ok=True)
        self._load_events()
        self._generate_nfp_dates()

    @staticmethod
    def _parse_utc_naive(val: Any) -> datetime:
        """Parse ISO-8601 string (including 'Z' or '+HH:MM') or datetime into naive UTC (QX-18)."""
        if isinstance(val, datetime):
            dt = val
        elif isinstance(val, str):
            s = val.strip()
            if s.endswith("Z"):
                s = s[:-1] + "+00:00"
            dt = datetime.fromisoformat(s)
        else:
            raise ValueError(f"Unsupported datetime value: {val!r}")
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt

    def _severity(self, event_name: str) -> str:
        name_u = event_name.upper()
        if any(c in name_u for c in self.CRITICAL_EVENTS): return "CRITICAL"
        if any(m in name_u for m in self.MEDIUM_EVENTS):   return "MEDIUM"
        return "LOW"

    def _generate_nfp_dates(self):
        """NFP (Non-Farm Payrolls) is always released the first Friday of
        each month at 8:30am America/New_York — DST-aware UTC conversion (QX-18)."""
        now = datetime.utcnow()
        ny_tz = ZoneInfo("America/New_York") if ZoneInfo is not None else None
        for month_offset in range(0, 3):   # this month + next 2 months
            target_month = now.month + month_offset
            target_year  = now.year + (target_month - 1) // 12
            target_month = (target_month - 1) % 12 + 1
            first_day = datetime(target_year, target_month, 1)
            days_to_friday = (4 - first_day.weekday()) % 7   # 4=Friday
            first_friday = first_day + timedelta(days=days_to_friday)
            if ny_tz is not None:
                nfp_local = datetime(first_friday.year, first_friday.month, first_friday.day, 8, 30, 0, tzinfo=ny_tz)
                nfp_dt = nfp_local.astimezone(timezone.utc).replace(tzinfo=None)
            else:
                # Fallback if tzdata unavailable: 8:30 AM US Eastern (~Mar-Nov EDT=12:30, else EST=13:30)
                nfp_dt = first_friday.replace(hour=13, minute=30, second=0, microsecond=0)
            if nfp_dt > now - timedelta(days=1):
                exists = False
                for e in self._events:
                    if e.get("name") == "NFP":
                        try:
                            if abs((self._parse_utc_naive(e["datetime"]) - nfp_dt).days) < 2:
                                exists = True
                                break
                        except Exception:
                            continue
                if not exists:
                    self._events.append({
                        "name": "NFP", "severity": "CRITICAL",
                        "datetime": nfp_dt.isoformat() + "Z", "source": "calculated"})

    def add_event(self, name: str, event_datetime: str, severity: Optional[str] = None):
        """Manually add a known event (e.g. confirmed FOMC date)."""
        parsed = self._parse_utc_naive(event_datetime)
        sev = severity or self._severity(name)
        self._events.append({"name": name, "severity": sev,
                            "datetime": parsed.isoformat() + "Z", "source": "manual"})
        self._save_events()
        log.info(f"NewsEventShield: added {name} ({sev}) at {parsed.isoformat()}Z")

    def check(self, now: Optional[datetime] = None) -> dict:
        """
        Check if trading should be blocked or de-risked right now.
        Returns: {blocked, size_multiplier, active_event, reason}
        """
        now_utc = self._parse_utc_naive(now) if now is not None else datetime.utcnow()
        kept = []
        for e in self._events:
            try:
                if self._parse_utc_naive(e["datetime"]) > now_utc - timedelta(days=1):
                    kept.append(e)
            except Exception:
                continue
        self._events = kept

        for event in self._events:
            try:
                ev_time = self._parse_utc_naive(event["datetime"])
            except (ValueError, TypeError):
                continue
            window = self.BLOCK_WINDOWS.get(event["severity"], self.BLOCK_WINDOWS["LOW"])
            before = timedelta(minutes=window.get("before_min", 0))
            after  = timedelta(minutes=window.get("after_min",  0))

            if event["severity"] in ("CRITICAL", "MEDIUM"):
                if ev_time - before <= now_utc <= ev_time + after:
                    mins_to_event = (ev_time - now_utc).total_seconds() / 60
                    return {
                        "blocked": True, "size_multiplier": 0.0,
                        "active_event": event["name"], "severity": event["severity"],
                        "reason": (f"{event['severity']} event '{event['name']}' "
                                  f"{'in' if mins_to_event > 0 else 'was'} "
                                  f"{abs(mins_to_event):.0f}min — trading blocked"),
                    }
            else:   # LOW severity — never blocks, just check if "active" for size reduction
                low_window = timedelta(minutes=30)
                if abs((ev_time - now_utc).total_seconds()) < low_window.total_seconds():
                    return {
                        "blocked": False,
                        "size_multiplier": window.get("size_reduction", 0.50),
                        "active_event": event["name"], "severity": "LOW",
                        "reason": f"Low-severity event '{event['name']}' nearby — size reduced",
                    }

        return {"blocked": False, "size_multiplier": 1.0,
                "active_event": None, "severity": None, "reason": "No active events"}

    def status(self) -> dict:
        now_utc = datetime.utcnow()
        upcoming_pairs = []
        for e in self._events:
            try:
                dt = self._parse_utc_naive(e["datetime"])
                if dt > now_utc:
                    upcoming_pairs.append((dt, e))
            except Exception:
                continue
        upcoming = [e for _, e in sorted(upcoming_pairs, key=lambda x: x[0])][:5]
        return {"total_events_tracked": len(self._events),
                "upcoming": [{"name": e["name"], "severity": e["severity"],
                             "datetime": e["datetime"][:16]} for e in upcoming]}

    def _save_events(self):
        try:
            atomic_write_json(self._path, self._events, indent=2, allow_nan=False)
        except Exception as exc:
            log.warning(f"NewsEventShield save failed: {exc}")

    def _load_events(self):
        try:
            if os.path.exists(self._path):
                with open(self._path) as f:
                    self._events = json.load(f)
                log.info(f"NewsEventShield: loaded {len(self._events)} events")
        except Exception as _load_exc:
            log.debug(f"NewsEventShield: failed to load persisted state ({_load_exc}); continuing with defaults")


# ═══════════════════════════════════════════════════════════════════════
# §D4  CROSS ASSET INTELLIGENCE
#      BTC/ETH/DXY/Gold/Nasdaq + VIX correlation monitoring
#      Free via yfinance — institutional-grade macro context at zero cost
# ═══════════════════════════════════════════════════════════════════════
class CrossAssetIntelligence:
    """
    Most retail bots look only at the asset's own chart. Institutions
    watch the broader macro picture. This engine tracks free cross-asset
    data and flags risk-off conditions that suppress long signals across
    ALL risk assets, including crypto.

    Tracked (all free via yfinance, no API key):
      DXY   (Dollar Index)    — ^DXY or proxy
      Gold  (Gold futures)    — GC=F
      Nasdaq                  — ^IXIC
      VIX   (Volatility Index)— ^VIX  — added per reviewer: "VIX is free,
                                          when VIX spikes risk assets suffer"

    Risk-off signal: VIX spiking + DXY rising + Nasdaq falling + Gold rising
    simultaneously = classic flight-to-safety. Crypto (a risk asset) usually
    falls in this scenario regardless of its own technical setup.

    Gracefully degrades if yfinance unavailable or network blocked —
    returns neutral (no penalty/bonus) rather than crashing.
    """

    CACHE_TTL_MINUTES = 30
    TICKERS = {"dxy": "DX-Y.NYB", "gold": "GC=F",
               "nasdaq": "^IXIC", "vix": "^VIX"}

    def __init__(self):
        self._cache: Dict[str, dict] = {}
        self._cache_time: Optional[datetime] = None
        self._yf_available = self._check_yfinance()
        self._path = state_path("brain_data/cross_asset_cache.json")
        os.makedirs(os.path.dirname(os.path.abspath(self._path)) or "brain_data", exist_ok=True)

    def _check_yfinance(self) -> bool:
        try:
            import yfinance as yf
            return True
        except ImportError:
            log.info("CrossAssetIntelligence: yfinance not installed — "
                     "run 'pip install yfinance' for cross-asset signals. "
                     "Returning neutral until then.")
            return False

    def _fetch_fresh(self) -> dict:
        if not self._yf_available:
            return self._neutral()
        try:
            import yfinance as yf
            result = {}
            for key, ticker in self.TICKERS.items():
                try:
                    data = yf.Ticker(ticker).history(period="5d", interval="1d")
                    if len(data) >= 2:
                        cur  = float(data["Close"].iloc[-1])
                        prev = float(data["Close"].iloc[-2])
                        chg  = (cur - prev) / prev * 100
                        result[key] = {"price": round(cur, 2), "change_pct": round(chg, 2)}
                except Exception as exc:
                    log.debug(f"CrossAsset fetch {key}: {exc}")
                    result[key] = None
            return result
        except Exception as exc:
            log.warning(f"CrossAssetIntelligence fetch: {exc}")
            return self._neutral()

    def _neutral(self) -> dict:
        return {k: None for k in self.TICKERS}

    def analyze(self) -> dict:
        """
        Returns cross-asset analysis with risk-off detection.
        Cached for CACHE_TTL_MINUTES to avoid excessive API calls.
        """
        now = datetime.utcnow()
        if (self._cache_time is None or
                (now - self._cache_time).total_seconds() > self.CACHE_TTL_MINUTES * 60):
            self._cache = self._fetch_fresh()
            self._cache_time = now
            self._save_cache()

        data = self._cache
        vix   = data.get("vix")
        dxy   = data.get("dxy")
        gold  = data.get("gold")
        nasdaq= data.get("nasdaq")

        risk_off_signals = 0
        notes = []

        if vix and vix["change_pct"] > 8:
            risk_off_signals += 1
            notes.append(f"VIX spiking +{vix['change_pct']:.1f}% — fear rising")
        if dxy and dxy["change_pct"] > 0.5:
            risk_off_signals += 1
            notes.append(f"DXY strengthening +{dxy['change_pct']:.1f}% — flight to dollar")
        if nasdaq and nasdaq["change_pct"] < -1.0:
            risk_off_signals += 1
            notes.append(f"Nasdaq falling {nasdaq['change_pct']:.1f}% — risk assets weak")
        if gold and gold["change_pct"] > 0.8:
            risk_off_signals += 1
            notes.append(f"Gold rising +{gold['change_pct']:.1f}% — safe haven demand")

        risk_off = risk_off_signals >= 2   # at least 2 of 4 confirm
        bias_adjustment = -10.0 if risk_off else (5.0 if risk_off_signals == 0 else 0.0)

        return {
            "available":        self._yf_available,
            "risk_off":         risk_off,
            "risk_off_signals": risk_off_signals,
            "bias_adjustment":  bias_adjustment,   # subtract from BUY confidence if risk_off
            "vix":              vix,
            "dxy":              dxy,
            "gold":             gold,
            "nasdaq":           nasdaq,
            "notes":            notes,
            "checked_at":       now.isoformat(),
        }

    def status(self) -> dict:
        return {"yfinance_available": self._yf_available,
                "last_fetch": self._cache_time.isoformat() if self._cache_time else None,
                "cached_data": self._cache}

    def _save_cache(self):
        try:
            with open(self._path, "w") as f:
                json.dump({"cache": self._cache,
                           "cache_time": self._cache_time.isoformat() if self._cache_time else None},
                          f, default=str)
        except OSError: pass


# ═══════════════════════════════════════════════════════════════════════
# §D5  MICROSTRUCTURE ENGINE V2
#      Upgrades Phase C's lowest-scored component (82/100)
#      Genuine buy/sell-tagged volume via Binance aggTrades REST endpoint
#      + Cumulative Volume Delta (CVD) + separate aggressive buy/sell ratios
# ═══════════════════════════════════════════════════════════════════════
class MicrostructureEngineV2:
    """
    Phase C's MicrostructureEngine derived volume delta from candle
    direction (close>open = "buy volume") — a reasonable OHLCV-only proxy,
    but not genuine trade-flow data. This was correctly flagged as the
    weakest Phase C component (82/100).

    V2 upgrade: uses Binance's free public aggTrades REST endpoint, which
    returns individual aggregated trades WITH the isBuyerMaker flag — this
    tells us definitively whether each trade was buyer-initiated or
    seller-initiated (genuine trade-flow data, not inferred from candle
    shape). This is honest framing: it is trade-flow intelligence from
    real executed trades, not a reconstructed order book — true L2 depth
    still requires a paid feed. A persistent async WebSocket was
    considered but rejected: this bot's architecture is a synchronous
    per-candle polling loop, and a single REST call to aggTrades at
    candle-close achieves the same genuine-tagged-volume result without
    requiring an async refactor that would add fragility for a phone-based
    deployment with no formal coding background maintaining it.

    New capabilities beyond V1:
      Cumulative Volume Delta (CVD) — running total of buy-sell volume,
        not just per-candle (reveals sustained accumulation/distribution
        invisible in single-candle deltas)
      Aggressive Buy Ratio / Aggressive Sell Ratio — kept SEPARATE rather
        than combined into one score (reviewer correction — combining
        them loses information about which side is actually dominant)

    Fully backward compatible: produces the same microstructure_score,
    micro_bias, micro_notes keys Phase C's pipeline already consumes,
    so no pipeline rewiring is needed — only the instantiation changes.
    """

    AGGTRADES_LIMIT = 500
    CVD_WINDOW       = 20   # candles of CVD history to maintain

    def __init__(self, fetcher: Any = None):
        self._fetcher      = fetcher   # reuse existing DataFetcher's exchange connection
        self._cvd_history:  List[float] = []
        self._cvd_running:  float = 0.0
        self._last_agg_fetch: Optional[datetime] = None
        self._agg_cache:    Optional[dict] = None
        self._unavailable_reason: Optional[str] = None
        self._exchange_id:  str = self._resolve_exchange_id()
        self._path = state_path("brain_data/microstructure_v2.json")
        os.makedirs(os.path.dirname(os.path.abspath(self._path)) or "brain_data", exist_ok=True)
        self._load()

    def _resolve_exchange_id(self) -> str:
        if self._fetcher is not None:
            cfg = getattr(self._fetcher, "cfg", None) or {}
            ex_id = str(cfg.get("exchange", "binance") or "binance").strip().lower()
            if ex_id:
                return ex_id
        return "binance"

    def _fetch_agg_trades(self, symbol: str) -> Optional[dict]:
        """
        Fetch recent trades using the configured exchange adapter, falling back
        to Binance's public aggTrades endpoint ONLY when Binance public mode is
        configured. Non-Binance exchanges without public fetchTrades support
        gracefully disable genuine trade-flow microstructure with an explicit status.
        Cached for 30s to avoid excessive calls within the same candle cycle.
        """
        now = datetime.utcnow()
        exchange_id = self._resolve_exchange_id()
        self._exchange_id = exchange_id
        if (self._last_agg_fetch and
                (now - self._last_agg_fetch).total_seconds() < 30 and
                self._agg_cache is not None and
                self._agg_cache.get("exchange") == exchange_id):
            return self._agg_cache

        self._unavailable_reason = None
        cfg = (getattr(self._fetcher, "cfg", None) or {}) if self._fetcher is not None else {}
        data_mode = str(
            cfg.get("market_data_mode", "testnet" if cfg.get("testnet") else "public")
        ).strip().lower()
        fetcher_ex = getattr(self._fetcher, "_ex", None) if self._fetcher is not None else None

        # 1. Prefer the configured exchange adapter itself when fetchTrades is supported
        if fetcher_ex is not None:
            try:
                has_trades = bool(getattr(fetcher_ex, "has", {}).get("fetchTrades", False))
            except Exception:
                has_trades = False
            if not has_trades or not callable(getattr(fetcher_ex, "fetch_trades", None)):
                self._unavailable_reason = f"public_trades_unsupported:{exchange_id}"
                return None
            try:
                trades = fetcher_ex.fetch_trades(symbol, limit=self.AGGTRADES_LIMIT)
                if not trades:
                    self._unavailable_reason = f"no_public_trades_returned:{exchange_id}"
                    return None
                buy_vol = 0.0
                sell_vol = 0.0
                valid_trades = 0
                for t in trades:
                    qty_raw = t.get("amount", t.get("q", 0)) if isinstance(t, dict) else 0
                    try:
                        qty = float(qty_raw)
                    except (TypeError, ValueError):
                        continue
                    if not is_valid_finite_number(qty, strictly_positive=True):
                        continue
                    side = str(t.get("side", "")).strip().lower()
                    if side == "buy":
                        buy_vol += qty
                        valid_trades += 1
                    elif side == "sell":
                        sell_vol += qty
                        valid_trades += 1
                    elif isinstance(t.get("info"), dict) and "m" in t["info"]:
                        if bool(t["info"]["m"]):
                            sell_vol += qty
                        else:
                            buy_vol += qty
                        valid_trades += 1
                if valid_trades == 0 or (buy_vol + sell_vol) <= 0:
                    self._unavailable_reason = f"no_directional_trades:{exchange_id}"
                    return None
                result = {
                    "buy_vol": buy_vol,
                    "sell_vol": sell_vol,
                    "n_trades": valid_trades,
                    "exchange": exchange_id,
                    "fetched_at": now.isoformat(),
                }
                self._agg_cache = result
                self._last_agg_fetch = now
                return result
            except Exception as exc:
                log.debug(f"MicrostructureV2 fetch_trades ({exchange_id}): {exc}")
                self._unavailable_reason = f"public_trades_error:{exchange_id}"
                return None

        # 2. Never hit Binance endpoints if a different exchange was configured
        if exchange_id != "binance":
            self._unavailable_reason = f"public_trades_unavailable_for_exchange:{exchange_id}"
            return None
        if data_mode == "testnet":
            self._unavailable_reason = "public_trades_disabled_in_testnet_mode"
            return None

        try:
            import requests
            binance_symbol = symbol.replace("/", "")
            url = "https://api.binance.com/api/v3/aggTrades"
            resp = requests.get(url, params={
                "symbol": binance_symbol, "limit": self.AGGTRADES_LIMIT
            }, timeout=5)
            if resp.status_code != 200:
                self._unavailable_reason = f"aggtrades_http_{resp.status_code}"
                return None
            trades = resp.json()
            if not trades:
                self._unavailable_reason = "aggtrades_empty"
                return None

            buy_vol  = 0.0
            sell_vol = 0.0
            valid_trades = 0
            for t in trades:
                try:
                    qty = float(t.get("q", 0))
                except (TypeError, ValueError):
                    continue
                if not is_valid_finite_number(qty, strictly_positive=True):
                    continue
                is_buyer_maker = bool(t.get("m", False))
                if is_buyer_maker:
                    sell_vol += qty   # aggressive seller
                else:
                    buy_vol  += qty   # aggressive buyer
                valid_trades += 1

            if valid_trades == 0 or (buy_vol + sell_vol) <= 0:
                self._unavailable_reason = "aggtrades_invalid"
                return None

            result = {"buy_vol": buy_vol, "sell_vol": sell_vol,
                      "n_trades": valid_trades, "exchange": exchange_id,
                      "fetched_at": now.isoformat()}
            self._agg_cache = result
            self._last_agg_fetch = now
            return result
        except Exception as exc:
            log.debug(f"MicrostructureV2 aggTrades fetch: {exc}")
            self._unavailable_reason = "aggtrades_fetch_error"
            return None

    def analyze(self, df: pd.DataFrame, symbol: Optional[str] = None) -> dict:
        """
        Full V2 analysis. Falls back to V1-style OHLCV proxy if public trades
        are unavailable for the configured exchange (or network restricted /
        symbol not passed) — never crashes and reports explicit status.
        """
        if df is None or len(df) < 10:
            return self._default()

        result = {
            "volume_delta_score":   50.0,
            "aggression_score":     50.0,
            "absorption_detected":  False,
            "liquidity_vacuum":     False,
            "microstructure_score": 50.0,
            "micro_bias":           0,
            "micro_notes":          [],
            # V2 new fields
            "cvd":                  round(self._cvd_running, 2),
            "cvd_trend":             "neutral",
            "aggressive_buy_ratio":  0.5,
            "aggressive_sell_ratio": 0.5,
            "genuine_trade_data":    False,
            "exchange":              self._resolve_exchange_id(),
            "microstructure_status": "INITIALIZING",
        }

        agg = self._fetch_agg_trades(symbol) if symbol else None
        if not symbol and not self._unavailable_reason:
            self._unavailable_reason = "no_symbol_provided"

        if agg and (agg["buy_vol"] + agg["sell_vol"]) > 0:
            # ── Genuine trade-flow data available ────────────────────
            total = agg["buy_vol"] + agg["sell_vol"]
            buy_ratio  = agg["buy_vol"]  / total
            sell_ratio = agg["sell_vol"] / total
            result["aggressive_buy_ratio"]  = round(buy_ratio,  3)
            result["aggressive_sell_ratio"] = round(sell_ratio, 3)
            result["genuine_trade_data"]    = True
            result["microstructure_status"] = f"ACTIVE:{result['exchange']}"

            # Update CVD (cumulative volume delta)
            candle_delta = agg["buy_vol"] - agg["sell_vol"]
            if is_valid_finite_number(candle_delta):
                self._cvd_running += candle_delta
                self._cvd_history.append(self._cvd_running)
                if len(self._cvd_history) > self.CVD_WINDOW:
                    self._cvd_history = self._cvd_history[-self.CVD_WINDOW:]
            result["cvd"] = round(self._cvd_running, 2)

            if len(self._cvd_history) >= 5:
                cvd_slope = self._cvd_history[-1] - self._cvd_history[-5]
                result["cvd_trend"] = ("accumulating" if cvd_slope > 0
                                       else "distributing" if cvd_slope < 0
                                       else "neutral")

            vd_score = float(np.clip(buy_ratio * 100, 0, 100))
            result["volume_delta_score"] = round(vd_score, 1)

            if buy_ratio > 0.62:
                result["micro_notes"].append(
                    f"Genuine buy pressure: {buy_ratio:.0%} aggressive buys")
            elif sell_ratio > 0.62:
                result["micro_notes"].append(
                    f"Genuine sell pressure: {sell_ratio:.0%} aggressive sells")
            if result["cvd_trend"] == "accumulating":
                result["micro_notes"].append("CVD accumulating — sustained buy-side dominance")
            elif result["cvd_trend"] == "distributing":
                result["micro_notes"].append("CVD distributing — sustained sell-side dominance")

            aggression_score = vd_score   # with genuine data, this IS the aggression measure
            result["aggression_score"] = round(aggression_score, 1)

        else:
            # ── Fallback: OHLCV-derived proxy (V1 method) ─────────────
            reason = self._unavailable_reason or "aggTrades_unavailable"
            result["microstructure_status"] = f"DISABLED_PROXY:{reason}"
            df_c = df.tail(10).copy()
            df_c["is_bull"]  = (df_c["close"] > df_c["open"]).astype(float)
            df_c["buy_vol"]  = df_c["volume"] * df_c["is_bull"]
            df_c["sell_vol"] = df_c["volume"] * (1 - df_c["is_bull"])
            total_vol = float(df_c["volume"].sum())
            if is_valid_finite_number(total_vol, strictly_positive=True):
                delta_ratio = float(df_c["buy_vol"].sum() - df_c["sell_vol"].sum()) / total_vol
                if is_valid_finite_number(delta_ratio):
                    vd_score = float(np.clip((delta_ratio + 1) / 2 * 100, 0, 100))
                    result["volume_delta_score"]    = round(vd_score, 1)
                    result["aggressive_buy_ratio"]  = round((delta_ratio + 1) / 2, 3)
                    result["aggressive_sell_ratio"] = round(1 - (delta_ratio + 1) / 2, 3)
            result["micro_notes"].append(f"Using OHLCV proxy ({reason})")

        # ── Absorption + liquidity vacuum (same logic as V1, kept) ────
        row     = df.iloc[-1]
        atr14   = float(row.get("atr14", 0) or 0)
        vol_r   = float(row.get("vol_ratio", 1) or 1)
        c_range = float(row.get("candle_range", 0) or
                       (float(row.get("high",0)) - float(row.get("low",0))))
        if is_valid_finite_number(atr14, strictly_positive=True) and is_valid_finite_number(vol_r, positive_only=True) and is_valid_finite_number(c_range, positive_only=True):
            range_vs_atr = c_range / atr14
            absorption = (range_vs_atr < 0.5 and vol_r > 1.5)
            vacuum     = (range_vs_atr > 1.5 and vol_r < 0.7)
            result["absorption_detected"] = absorption
            result["liquidity_vacuum"]    = vacuum
            if absorption:
                result["micro_notes"].append(f"Absorption: range {range_vs_atr:.2f}xATR + vol {vol_r:.1f}x")
            if vacuum:
                result["micro_notes"].append(f"Liquidity vacuum: range {range_vs_atr:.1f}xATR + thin vol {vol_r:.1f}x")

        # ── Composite score ────────────────────────────────────────────
        micro = (result["volume_delta_score"] * 0.40 +
                result["aggression_score"]    * 0.35 +
                (50.0 if not result["absorption_detected"] else 25.0) * 0.15 +
                (50.0 if not result["liquidity_vacuum"]    else 20.0) * 0.10)
        if not is_valid_finite_number(micro):
            micro = 50.0
        result["microstructure_score"] = round(float(np.clip(micro, 0, 100)), 1)
        result["micro_bias"] = (1 if micro > 62 else (-1 if micro < 38 else 0))

        self._save()
        return result

    def _default(self) -> dict:
        return {"volume_delta_score": 50.0, "aggression_score": 50.0,
                "absorption_detected": False, "liquidity_vacuum": False,
                "microstructure_score": 50.0, "micro_bias": 0, "micro_notes": [],
                "cvd": 0.0, "cvd_trend": "neutral",
                "aggressive_buy_ratio": 0.5, "aggressive_sell_ratio": 0.5,
                "genuine_trade_data": False,
                "exchange": self._resolve_exchange_id(),
                "microstructure_status": "INSUFFICIENT_DATA"}

    def status(self) -> dict:
        return {"cvd_running": round(self._cvd_running, 2),
                "cvd_history_len": len(self._cvd_history),
                "exchange": self._exchange_id,
                "unavailable_reason": self._unavailable_reason,
                "last_agg_fetch": self._last_agg_fetch.isoformat() if self._last_agg_fetch else None}

    def _save(self):
        try:
            atomic_write_json(self._path, {
                "cvd_running": self._cvd_running if is_valid_finite_number(self._cvd_running) else 0.0,
                "cvd_history": [x for x in self._cvd_history if is_valid_finite_number(x)],
            })
        except OSError:
            pass

    def _load(self):
        try:
            if os.path.exists(self._path):
                with open(self._path) as f: d = json.load(f)
                cvd_val = float(d.get("cvd_running", 0.0))
                self._cvd_running = cvd_val if is_valid_finite_number(cvd_val) else 0.0
                raw_hist = d.get("cvd_history", [])
                self._cvd_history = [float(x) for x in raw_hist if is_valid_finite_number(x)]
        except Exception as _load_exc:
            log.debug(f"MicrostructureEngineV2: failed to load persisted state ({_load_exc}); continuing with defaults")


# ═══════════════════════════════════════════════════════════════════════
# §D6  INSTITUTIONAL ANALYTICS DASHBOARD
#      Full professional metric report — what you'd show before real capital
#      New CLI mode: python quantex_phase_d.py --analytics
# ═══════════════════════════════════════════════════════════════════════
class InstitutionalAnalyticsDashboard:
    """
    Single comprehensive report combining every analytics signal the
    system has accumulated across all phases. This is the document you
    would actually present to justify (or not justify) real capital.

    Metrics included:
      Sharpe Ratio, Sortino Ratio, Calmar Ratio — standard risk-adjusted
        return measures (Sortino only penalizes downside vol; Calmar
        uses max drawdown as the risk denominator)
      Max Drawdown, Recovery Factor — worst peak-to-trough and how
        efficiently the system recovers from it
      Profit Factor — gross profit / gross loss
      Win Rate, Average R-multiple — basic but essential trade stats
      Regime Performance Matrix — win rate broken down by market regime
        (pulls from TradeJournalAI's regime tracking)
      PSI Drift Score — current MarketDriftEngine status per feature
      Confidence Reliability Curve — does 70% stated confidence really
        mean ~70% actual win rate? (visual proof calibration works)
    """

    def generate(self, journal: "TradeJournalAI",
                drift_engine: Optional["MarketDriftEngine"],
                calibrator: Optional["ProbabilityCalibrator"],
                account: Optional[Any] = None) -> dict:
        """Build the full report dict (printable + JSON-exportable)."""
        closed = [t for t in journal._journal
                 if t.get("outcome") is not None and t.get("pnl_pct") is not None]

        report = {"generated_at": datetime.utcnow().isoformat(),
                  "n_trades": len(closed)}

        # STAGE V (Finding #9): disclose data lineage explicitly rather
        # than silently reporting a possibly-truncated window as if it
        # were the complete history.
        report["data_lineage"] = journal.truncation_status()

        if len(closed) < 10:
            report["status"] = "insufficient_data"
            report["message"] = f"Need 10+ closed trades for meaningful analytics (have {len(closed)})"
            return report

        pnls     = np.array([t["pnl_pct"] for t in closed])
        outcomes = np.array([t["outcome"] for t in closed])
        wins     = pnls[outcomes == 1]
        losses   = pnls[outcomes == 0]

        # ── Win rate + Profit Factor ──────────────────────────────────
        win_rate     = float(np.mean(outcomes)) * 100
        gross_profit = float(np.sum(wins))   if len(wins)   > 0 else 0.0
        gross_loss   = float(abs(np.sum(losses))) if len(losses) > 0 else 1e-9
        profit_factor= gross_profit / max(gross_loss, 1e-9)

        # ── Average R-multiple ────────────────────────────────────────
        avg_win  = float(np.mean(wins))         if len(wins)   > 0 else 0.0
        avg_loss = float(abs(np.mean(losses)))  if len(losses) > 0 else 1e-9
        avg_r    = avg_win / max(avg_loss, 1e-9)

        # ── Sharpe / Sortino ──────────────────────────────────────────
        # STAGE V FIX (Finding #3, third confirmed instance of the same
        # bug already fixed in Backtester and WalkForwardValidationEngine):
        # previously annualized with a fixed sqrt(252), correct only if
        # trades occur at exactly one per calendar day. This is the
        # Sharpe/Sortino that actually reaches /api/analytics and the
        # Readiness Gate, so this was the highest-impact instance of the
        # three. Now derives the annualization factor from the REAL
        # observed trade frequency (elapsed time between first and last
        # trade, divided into the actual trade count) via
        # infer_annualization_factor(), instead of assuming daily bars.
        entry_times = []
        for t in closed:
            try:
                entry_times.append(datetime.fromisoformat(t.get("time_open", "")))
            except (ValueError, TypeError):
                continue
        ann_factor = infer_annualization_factor(entry_times)
        sharpe = float(np.mean(pnls) / max(np.std(pnls), 1e-9)) * ann_factor
        downside = pnls[pnls < 0]
        sortino  = (float(np.mean(pnls) / max(np.std(downside), 1e-9)) * ann_factor
                   if len(downside) > 1 else sharpe)

        # ── Max Drawdown + Calmar + Recovery Factor ─────────────────
        cum   = np.cumprod(1 + pnls / 100)
        peak  = np.maximum.accumulate(cum)
        dd    = (peak - cum) / np.maximum(peak, 1e-9)
        max_dd= float(np.max(dd)) * 100
        total_return = float((cum[-1] - 1) * 100)
        calmar = total_return / max(max_dd, 1e-9)
        recovery_factor = total_return / max(max_dd, 1e-9)   # same formula, standard definition

        # ── Regime Performance Matrix ─────────────────────────────────
        regime_matrix = {}
        for r in ["trend", "range", "breakout", "volatile"]:
            sub = [t for t in closed if t.get("regime") == r]
            if len(sub) >= 3:
                regime_matrix[r] = {
                    "n": len(sub),
                    "win_rate": round(sum(t["outcome"] for t in sub) / len(sub) * 100, 1),
                    "avg_pnl":  round(float(np.mean([t["pnl_pct"] for t in sub])), 3),
                }

        # ── PSI / Drift status ──────────────────────────────────────────
        drift_status = drift_engine.status() if drift_engine else {"frozen": False}

        # ── Confidence Reliability Curve ──────────────────────────────
        reliability = []
        for lo, hi in [(50,60),(60,70),(70,80),(80,90),(90,100)]:
            sub = [t for t in closed if lo <= t.get("confidence", 0) < hi]
            if len(sub) >= 3:
                actual_wr = sum(t["outcome"] for t in sub) / len(sub) * 100
                reliability.append({"confidence_band": f"{lo}-{hi}%",
                                   "stated_confidence": (lo + hi) / 2,
                                   "actual_win_rate": round(actual_wr, 1),
                                   "n": len(sub),
                                   "calibration_gap": round(actual_wr - (lo+hi)/2, 1)})

        # ── Phase E (E4): Expectancy ───────────────────────────────────
        # Expectancy = (avg_win * win_prob) - (avg_loss * loss_prob)
        # Tells you the expected $ value of the NEXT trade, on average.
        win_prob  = win_rate / 100
        loss_prob = 1 - win_prob
        expectancy = (avg_win * win_prob) - (avg_loss * loss_prob)

        # ── Phase E (E4): Statistical Confidence ────────────────────────
        # Sample-size-aware confidence in the reported win rate.
        n = len(closed)
        if n < 50:
            stat_confidence = "LOW"
            stat_reason = f"Small sample ({n} trades) — results may not be stable"
        elif n < 200:
            stat_confidence = "MEDIUM"
            stat_reason = f"Moderate sample ({n} trades) — directionally informative"
        else:
            stat_confidence = "HIGH"
            stat_reason = f"Large sample ({n} trades) — statistically reliable"

        # ── Phase E+/STAGE V: Statistical Significance Test ─────────────
        # STAGE V FIX (Finding #3): the original test compared win rate
        # to a 50% null, which is the wrong question for a strategy that
        # explicitly targets an asymmetric reward:risk ratio (a
        # profitable strategy can run below 50% win rate; a >50% win
        # rate can still lose money if losses run larger than wins). It
        # also treated every trade as an independent Bernoulli draw,
        # which contradicts this system's own PortfolioExposureGuardian
        # -- built specifically because correlated-asset trades are NOT
        # independent. Both are fixed below: the PRIMARY test is now
        # expectancy (mean R-multiple) against a breakeven null of 0,
        # with an autocorrelation-corrected effective sample size, plus
        # a reported statistical power so a passing p-value can't be
        # mistaken for an adequately-powered test. The original win-rate
        # test is kept, clearly relabeled as secondary/diagnostic.
        sig_test = self._significance_test(pnls, win_rate / 100, n, null_p=0.50)

        report.update({
            "status":          "complete",
            "win_rate":         round(win_rate, 1),
            "profit_factor":    round(profit_factor, 2),
            "avg_r_multiple":   round(avg_r, 2),
            "expectancy":       round(expectancy, 4),
            "statistical_confidence": stat_confidence,
            "statistical_confidence_reason": stat_reason,
            "significance_test": sig_test,
            "sharpe_ratio":     round(sharpe, 2),
            "sortino_ratio":    round(sortino, 2),
            "calmar_ratio":     round(calmar, 2),
            "max_drawdown_pct": round(max_dd, 2),
            "recovery_factor":  round(recovery_factor, 2),
            "total_return_pct": round(total_return, 2),
            "regime_performance_matrix": regime_matrix,
            "drift_status":     drift_status,
            "confidence_reliability_curve": reliability,
            "calibrator_active": bool(calibrator and calibrator.trained),
        })
        return report

    @staticmethod
    def _normal_cdf(x: float) -> float:
        return 0.5 * (1 + math.erf(x / math.sqrt(2)))

    @staticmethod
    def _effective_sample_size(x: np.ndarray, n: int) -> Tuple[float, float]:
        """
        STAGE V (Finding #3): AR(1)-based effective-sample-size
        correction. Trade outcomes/returns are frequently autocorrelated
        (shared regime exposure, correlated-asset positions the system's
        own PortfolioExposureGuardian exists to manage) -- treating n
        trades as n independent draws overstates precision. This
        estimates the lag-1 autocorrelation rho of the series and
        applies the standard AR(1) effective-N correction:
            n_eff = n * (1 - rho) / (1 + rho)
        Positive autocorrelation (the common case for clustered wins/
        losses) shrinks n_eff below n, correctly widening confidence
        intervals and raising p-values relative to the naive
        independent-trials assumption. Floored at 5% of n to avoid a
        degenerate near-zero effective sample from a single dominant
        autocorrelation estimate on a small series.
        """
        if n < 10:
            return float(n), 0.0
        x_c = x - np.mean(x)
        denom = float(np.sum(x_c ** 2))
        if denom < 1e-12:
            return float(n), 0.0
        rho = float(np.sum(x_c[:-1] * x_c[1:]) / denom)
        rho = float(np.clip(rho, -0.99, 0.99))
        if rho <= -0.999:
            eff_n = float(n)
        else:
            eff_n = n * (1 - rho) / (1 + rho)
        eff_n = float(np.clip(eff_n, max(n * 0.05, 5), n))
        return eff_n, rho

    def _power_at_effect(self, effect_size: float, n_eff: float,
                         alpha: float = 0.05) -> float:
        """Approximate two-sided power for a one-sample z/t-test, given a
        standardized effect size (mean / std) and an effective sample
        size. Normal approximation -- adequate for the n>=30-ish regime
        this test is meant to be used in; not claimed exact for very
        small samples, which is why this whole report also surfaces
        n and n_eff directly rather than hiding behind a single number."""
        z_alpha = 1.959963985  # two-sided alpha=0.05
        ncp = effect_size * math.sqrt(max(n_eff, 1e-9))
        power = (1 - self._normal_cdf(z_alpha - ncp)) + self._normal_cdf(-z_alpha - ncp)
        return float(np.clip(power, 0.0, 1.0))

    def _significance_test(self, pnls: np.ndarray, observed_p: float, n: int,
                           null_p: float = 0.50) -> dict:
        """
        PRIMARY test (STAGE V): one-sample test of mean R-multiple
        (expectancy) against a breakeven null of 0, using an
        autocorrelation-corrected effective sample size. This is the
        field ReadinessGate and the dashboard should treat as the
        statistical-significance verdict going forward.

        SECONDARY test (legacy, kept for continuity/comparison): the
        original one-sample binomial z-test of win rate against
        null_p=0.50. Retained because it's a familiar, easy-to-explain
        number, but it is not a valid stand-in for expectancy for any
        strategy whose reward:risk ratio isn't 1:1, and it does not
        correct for trade non-independence. Do not gate deployment
        decisions on the secondary test alone.
        """
        if n < 10:
            return {"status": "insufficient_data", "n": n}

        # ── PRIMARY: expectancy vs breakeven, autocorrelation-corrected ──
        mean_r = float(np.mean(pnls))
        std_r  = float(np.std(pnls, ddof=1)) if n > 1 else 0.0
        eff_n, rho = self._effective_sample_size(pnls, n)
        se_r = std_r / max(math.sqrt(eff_n), 1e-9)
        t_stat = mean_r / max(se_r, 1e-12) if se_r > 0 else 0.0
        p_expectancy = 2 * (1 - self._normal_cdf(abs(t_stat)))
        p_expectancy = max(p_expectancy, 1e-10)
        effect_size = mean_r / max(std_r, 1e-9)
        power = self._power_at_effect(effect_size, eff_n)

        if p_expectancy < 0.01:
            verdict = "HIGHLY_SIGNIFICANT"
        elif p_expectancy < 0.05:
            verdict = "SIGNIFICANT"
        elif p_expectancy < 0.10:
            verdict = "MARGINALLY_SIGNIFICANT"
        else:
            verdict = "NOT_SIGNIFICANT"

        power_note = (
            "Adequately powered (>=80%) to detect this effect size."
            if power >= 0.80 else
            f"UNDERPOWERED: at this sample size and effect size, this "
            f"test would only detect a true effect {power:.0%} of the "
            f"time even if one exists -- a NOT_SIGNIFICANT verdict here "
            f"could just as easily mean 'not enough data' as 'no edge'. "
            f"Treat {verdict} with proportional caution.")

        # ── SECONDARY (legacy): win rate vs 50%, independent-trials ──────
        se_wr = math.sqrt(null_p * (1 - null_p) / n)
        z_wr = (observed_p - null_p) / se_wr if se_wr > 0 else 0.0
        p_wr = max(2 * (1 - self._normal_cdf(abs(z_wr))), 1e-10)

        return {
            "status": "complete", "n": n, "n_effective": round(eff_n, 1),
            "lag1_autocorrelation": round(rho, 3),
            "primary_test": {
                "method": "one-sample t-test, mean R-multiple vs breakeven (0), "
                         "autocorrelation-corrected effective N",
                "mean_r_multiple": round(mean_r, 4),
                "t_statistic": round(t_stat, 3),
                "p_value": round(p_expectancy, 5),
                "effect_size": round(effect_size, 3),
                "statistical_power": round(power, 3),
                "power_note": power_note,
                "verdict": verdict,
            },
            "secondary_test_legacy": {
                "method": "one-sample binomial z-test, win rate vs 50% "
                         "(independent trials assumed -- see primary "
                         "test for the autocorrelation-corrected figure)",
                "observed_win_rate": round(observed_p * 100, 1),
                "null_hypothesis_win_rate": round(null_p * 100, 1),
                "z_score": round(z_wr, 3), "p_value": round(p_wr, 5),
            },
            "interpretation": (
                f"PRIMARY (expectancy): mean R-multiple {mean_r:+.3f} at "
                f"n={n} (n_effective={eff_n:.0f} after autocorrelation "
                f"correction, rho={rho:+.2f}) is "
                f"{'statistically significant' if p_expectancy < 0.05 else 'NOT statistically significant'} "
                f"vs breakeven (p={p_expectancy:.4f}, power={power:.0%}). {power_note}"),
        }

    def print_report(self, report: dict):
        sep = "=" * 64
        print(f"\n{sep}")
        print("  QUANTEX INSTITUTIONAL ANALYTICS DASHBOARD")
        print(f"  Generated: {report['generated_at'][:19]} UTC")
        print(sep)

        if report.get("status") == "insufficient_data":
            print(f"  {report['message']}")
            print(f"{sep}\n")
            return

        print(f"  Trades analyzed:       {report['n_trades']}")
        print(f"  Win Rate:              {report['win_rate']:.1f}%")
        print(f"  Profit Factor:         {report['profit_factor']:.2f}")
        print(f"  Avg R-Multiple:        {report['avg_r_multiple']:.2f}")
        print(f"  Expectancy:            {report.get('expectancy',0):+.4f} per $1 risked")
        print(f"  Statistical Confidence:{report.get('statistical_confidence','?'):>8} "
              f"({report.get('statistical_confidence_reason','')})")
        sig = report.get("significance_test", {})
        if sig.get("status") == "complete":
            pt = sig.get("primary_test", {})
            st = sig.get("secondary_test_legacy", {})
            print(f"  Significance (PRIMARY, expectancy):  {pt.get('verdict','?')} "
                  f"(p={pt.get('p_value','?')}, power={pt.get('statistical_power','?')}, "
                  f"n_eff={sig.get('n_effective','?')})")
            print(f"  Significance (secondary, win-rate):  z={st.get('z_score','?')} "
                  f"p={st.get('p_value','?')} vs {st.get('null_hypothesis_win_rate','?')}% chance "
                  f"-- diagnostic only, see primary test above")
        print("-" * 64)
        print("  RISK-ADJUSTED RETURNS")
        print(f"  Sharpe Ratio:          {report['sharpe_ratio']:.2f}")
        print(f"  Sortino Ratio:         {report['sortino_ratio']:.2f}")
        print(f"  Calmar Ratio:          {report['calmar_ratio']:.2f}")
        print(f"  Max Drawdown:          {report['max_drawdown_pct']:.2f}%")
        print(f"  Recovery Factor:       {report['recovery_factor']:.2f}")
        print(f"  Total Return:          {report['total_return_pct']:.2f}%")
        print("-" * 64)
        print("  REGIME PERFORMANCE MATRIX")
        for regime, stats in report.get("regime_performance_matrix", {}).items():
            print(f"    {regime:<10} n={stats['n']:<4} WR={stats['win_rate']:.1f}%  "
                  f"avg_pnl={stats['avg_pnl']:+.2f}%")
        print("-" * 64)
        print("  CONFIDENCE RELIABILITY (stated vs actual)")
        for r in report.get("confidence_reliability_curve", []):
            gap_flag = "OK" if abs(r["calibration_gap"]) < 10 else "WARN"
            print(f"    {r['confidence_band']:<10} stated~{r['stated_confidence']:.0f}%  "
                  f"actual={r['actual_win_rate']:.1f}%  gap={r['calibration_gap']:+.1f}%  [{gap_flag}]")
        print("-" * 64)
        ds = report.get("drift_status", {})
        print(f"  Model Frozen (drift):  {'YES — ' + ds.get('freeze_reason','') if ds.get('frozen') else 'No'}")
        print(f"{sep}\n")


# ═══════════════════════════════════════════════════════════════════════

# ═══════════════════════════════════════════════════════════════════════
# PHASE E — AUTONOMOUS VALIDATION & PAPER TRADING LAYER
# TradeDatabase · ExecutionSimulator · SystemHealthController
# ExperimentTracker · ReadinessGate
# PocketOptionAnalyzer · AIReviewAgent · BrokerAdapter
# ═══════════════════════════════════════════════════════════════════════

# ═══════════════════════════════════════════════════════════════════════
# §E1  TRADE DATABASE
#      Single source of truth — SQLite, two tables: TRADES + SIGNALS
#      Records every executed trade AND every rejected signal
#      (rejected signals teach the system too — reviewer's correct insight)
# ═══════════════════════════════════════════════════════════════════════
class TradeDatabase:
    """
    Before Phase E, trade data was scattered across signals.jsonl,
    explanations.jsonl, and trade_journal.json — no single queryable
    source of truth. This consolidates everything into SQLite (built
    into Python stdlib — zero new dependency, works on Pydroid3).

    TRADES table — every executed trade (filled, closed):
      id, symbol, time_open, time_close, direction, entry_price,
      exit_price, confidence, regime, strategy_version, risk_score,
      result, profit_loss_pct

    SIGNALS table — EVERY signal generated, including rejected ones:
      id, timestamp, symbol, signal, confidence, grade, approved,
      rejection_reason, regime, exec_score, quality_score

    Rejected signals are not noise — they are the dataset that proves
    whether the system's gates (quality/execution/portfolio/meta-labeler)
    are filtering correctly or too aggressively.

    THREAD SAFETY (Phase F fix): the dashboard runs the trading loop in
    one background thread while Flask/SocketIO handlers run in others.
    check_same_thread=False only disables sqlite3's ownership check —
    it does NOT make concurrent writes safe. A threading.Lock wraps
    every write method below so two threads can never interleave
    statements against the same connection, which was a real corruption
    risk in the original single-PC deployment. WAL journal mode is also
    enabled so readers (dashboard queries) don't block on writers (the
    trading loop), and busy_timeout makes any residual contention wait
    briefly and retry instead of throwing "database is locked".
    """

    DB_PATH = "brain_data/quantex_trades.db"

    def __init__(self):
        self.DB_PATH = state_path(self.DB_PATH)
        os.makedirs(os.path.dirname(os.path.abspath(self.DB_PATH)) or "brain_data", exist_ok=True)
        self._conn = None
        self._lock = threading.Lock()   # Phase F: serializes all writes
        self._connect()
        self._create_schema()

    def _connect(self):
        try:
            import sqlite3
            self._conn = sqlite3.connect(self.DB_PATH, check_same_thread=False)
            # Phase F: WAL mode lets dashboard reads proceed without
            # blocking on the trading loop's writes; busy_timeout makes
            # any brief write-write contention retry instead of erroring.
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA busy_timeout=5000")
        except Exception as exc:
            log.error(f"TradeDatabase connect failed: {exc}")
            self._conn = None

    def _create_schema(self):
        if not self._conn: return
        try:
            cur = self._conn.cursor()
            cur.execute("""
                CREATE TABLE IF NOT EXISTS trades (
                    id              TEXT PRIMARY KEY,
                    symbol          TEXT,
                    time_open       TEXT,
                    time_close      TEXT,
                    direction       INTEGER,
                    entry_price     REAL,
                    exit_price      REAL,
                    confidence      REAL,
                    regime          TEXT,
                    strategy_version TEXT,
                    risk_score      REAL,
                    result          TEXT,
                    profit_loss_pct REAL,
                    execution_mode  TEXT,
                    slippage_pct    REAL
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS signals (
                    id              TEXT PRIMARY KEY,
                    timestamp       TEXT,
                    symbol          TEXT,
                    signal          TEXT,
                    confidence      REAL,
                    grade           TEXT,
                    approved        INTEGER,
                    rejection_reason TEXT,
                    regime          TEXT,
                    exec_score      REAL,
                    quality_score   REAL
                )
            """)
            # Paper-accounting columns (additive migration; existing DBs are
            # upgraded in place, old rows keep NULLs).
            have = {r[1] for r in cur.execute("PRAGMA table_info(trades)").fetchall()}
            for col, typ in (("size_units", "REAL"), ("stop_price", "REAL"),
                             ("target_price", "REAL"), ("entry_fee", "REAL"),
                             ("exit_fee", "REAL"), ("gross_pnl", "REAL"),
                             ("net_pnl", "REAL"), ("exit_reason", "TEXT"),
                             ("exit_slippage_pct", "REAL")):
                if col not in have:
                    cur.execute(f"ALTER TABLE trades ADD COLUMN {col} {typ}")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_trades_time ON trades(time_open)")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_signals_time ON signals(timestamp)")
            self._conn.commit()
        except Exception as exc:
            log.error(f"TradeDatabase schema creation failed: {exc}")

    def record_signal(self, signal_id: str, symbol: str, signal: str,
                      confidence: float, grade: str, approved: bool,
                      rejection_reason: str, regime: str,
                      exec_score: float = 0.0, quality_score: float = 0.0):
        """Record EVERY signal — approved or rejected. Thread-safe (Phase F)."""
        if not self._conn: return
        with self._lock:
            try:
                cur = self._conn.cursor()
                cur.execute("""
                    INSERT OR REPLACE INTO signals
                    (id, timestamp, symbol, signal, confidence, grade,
                     approved, rejection_reason, regime, exec_score, quality_score)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?)
                """, (signal_id, datetime.utcnow().isoformat(), symbol, signal,
                      confidence, grade, int(approved), rejection_reason, regime,
                      exec_score, quality_score))
                self._conn.commit()
            except Exception as exc:
                log.warning(f"TradeDatabase record_signal: {exc}")

    def record_trade_open(self, trade_id: str, symbol: str, direction: int,
                          entry_price: float, confidence: float, regime: str,
                          strategy_version: str, risk_score: float,
                          execution_mode: str = "normal", slippage_pct: float = 0.0,
                          size_units: Optional[float] = None,
                          stop_price: Optional[float] = None,
                          target_price: Optional[float] = None,
                          entry_fee: Optional[float] = None) -> bool:
        """Record a trade as it opens. Refuses silent overwrite of duplicate IDs (QX-14)."""
        if not self._conn:
            return False
        if not trade_id or not is_valid_finite_number(entry_price, strictly_positive=True):
            log.error(f"TradeDatabase: invalid record_trade_open parameters (id={trade_id!r}, entry={entry_price!r})")
            return False
        with self._lock:
            try:
                cur = self._conn.cursor()
                cur.execute("""
                    INSERT INTO trades
                    (id, symbol, time_open, direction, entry_price, confidence,
                     regime, strategy_version, risk_score, execution_mode, slippage_pct,
                     size_units, stop_price, target_price, entry_fee)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """, (trade_id, symbol, datetime.utcnow().isoformat(), direction,
                      entry_price, confidence, regime, strategy_version, risk_score,
                      execution_mode, slippage_pct,
                      size_units, stop_price, target_price, entry_fee))
                self._conn.commit()
                return True
            except sqlite3.IntegrityError as exc:
                log.error(f"TradeDatabase duplicate trade_id refused ({trade_id}): {exc}")
                return False
            except Exception as exc:
                log.warning(f"TradeDatabase record_trade_open: {exc}")
                return False

    def record_trade_close(self, trade_id: str, exit_price: float,
                           result: str, profit_loss_pct: float,
                           exit_fee: Optional[float] = None,
                           gross_pnl: Optional[float] = None,
                           net_pnl: Optional[float] = None,
                           exit_reason: Optional[str] = None,
                           exit_slippage_pct: Optional[float] = None) -> bool:
        """Update an open trade record when it closes; refuses missing or already-closed rows (QX-14)."""
        if not self._conn:
            return False
        if not trade_id or not is_valid_finite_number(exit_price, strictly_positive=True):
            log.error(f"TradeDatabase: invalid record_trade_close parameters (id={trade_id!r}, exit={exit_price!r})")
            return False
        with self._lock:
            try:
                cur = self._conn.cursor()
                cur.execute("""
                    UPDATE trades SET time_close=?, exit_price=?, result=?, profit_loss_pct=?,
                                      exit_fee=?, gross_pnl=?, net_pnl=?, exit_reason=?,
                                      exit_slippage_pct=?
                    WHERE id=? AND time_close IS NULL
                """, (datetime.utcnow().isoformat(), exit_price, result,
                      profit_loss_pct, exit_fee, gross_pnl, net_pnl, exit_reason,
                      exit_slippage_pct, trade_id))
                if cur.rowcount != 1:
                    self._conn.rollback()
                    log.warning(f"TradeDatabase record_trade_close affected {cur.rowcount} rows for id={trade_id}")
                    return False
                self._conn.commit()
                return True
            except Exception as exc:
                log.warning(f"TradeDatabase record_trade_close: {exc}")
                return False

    def get_trades(self, limit: int = 500, closed_only: bool = True) -> List[dict]:
        """Thread-safe (Phase F) — reads also lock since a single
        sqlite3.Connection's cursors are not safe for concurrent
        execute() calls across threads, even under WAL mode."""
        if not self._conn: return []
        with self._lock:
            try:
                cur = self._conn.cursor()
                q = "SELECT * FROM trades"
                if closed_only: q += " WHERE time_close IS NOT NULL"
                q += " ORDER BY time_open DESC LIMIT ?"
                cur.execute(q, (limit,))
                cols = [d[0] for d in cur.description]
                return [dict(zip(cols, row)) for row in cur.fetchall()]
            except Exception as exc:
                log.warning(f"TradeDatabase get_trades: {exc}")
                return []

    def get_signals(self, limit: int = 500, rejected_only: bool = False) -> List[dict]:
        """Thread-safe (Phase F)."""
        if not self._conn: return []
        with self._lock:
            try:
                cur = self._conn.cursor()
                q = "SELECT * FROM signals"
                if rejected_only: q += " WHERE approved=0"
                q += " ORDER BY timestamp DESC LIMIT ?"
                cur.execute(q, (limit,))
                cols = [d[0] for d in cur.description]
                return [dict(zip(cols, row)) for row in cur.fetchall()]
            except Exception as exc:
                log.warning(f"TradeDatabase get_signals: {exc}")
                return []

    def get_stats(self) -> dict:
        """Quick summary stats — trades + signal rejection breakdown.
        Thread-safe (Phase F) — the whole multi-query sequence is locked
        as one unit so the counts are mutually consistent (a write
        landing mid-sequence could otherwise make n_rejected/n_signals
        disagree with each other)."""
        if not self._conn:
            return {"total_trades": 0, "total_signals": 0}
        with self._lock:
            try:
                cur = self._conn.cursor()
                cur.execute("SELECT COUNT(*) FROM trades WHERE time_close IS NOT NULL")
                n_closed = cur.fetchone()[0]
                cur.execute("SELECT COUNT(*) FROM trades")
                n_total = cur.fetchone()[0]
                cur.execute("SELECT COUNT(*) FROM signals")
                n_signals = cur.fetchone()[0]
                cur.execute("SELECT COUNT(*) FROM signals WHERE approved=0")
                n_rejected = cur.fetchone()[0]
                cur.execute("SELECT result, COUNT(*) FROM trades WHERE result IS NOT NULL GROUP BY result")
                result_breakdown = dict(cur.fetchall())
                cur.execute("SELECT rejection_reason, COUNT(*) FROM signals WHERE approved=0 "
                           "GROUP BY rejection_reason ORDER BY COUNT(*) DESC LIMIT 5")
                top_rejections = dict(cur.fetchall())
                return {
                    "total_trades_opened": n_total, "total_trades_closed": n_closed,
                    "total_signals": n_signals, "total_rejected": n_rejected,
                    "rejection_rate_pct": round(n_rejected / max(n_signals,1) * 100, 1),
                    "result_breakdown": result_breakdown,
                    "top_rejection_reasons": top_rejections,
                }
            except Exception as exc:
                log.warning(f"TradeDatabase get_stats: {exc}")
                return {"total_trades": 0, "total_signals": 0}

    def close(self):
        if self._conn:
            try: self._conn.close()
            except Exception: pass

    # ── Phase E+ : backup rotation ──────────────────────────────────
    def backup_rotate(self, max_backups: int = 5) -> Optional[str]:
        """
        Copy the current database to a timestamped backup file and
        prune old backups beyond max_backups. Call periodically (e.g.
        every N closed trades) to protect against corruption wiping
        out the entire trade history.

        Phase F fix: with WAL mode active, the most recently committed
        trades can still be sitting in a separate quantex_trades.db-wal
        file rather than the main .db file. Copying only the main file
        would silently produce a backup missing the newest trades —
        a real data-loss risk on recovery. wal_checkpoint(TRUNCATE)
        forces everything to merge into the main file first, so the
        copy captures the complete, current state.
        """
        if not os.path.exists(self.DB_PATH):
            return None
        try:
            import shutil
            with self._lock:
                if self._conn:
                    try:
                        self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    except Exception as exc:
                        log.warning(f"TradeDatabase wal_checkpoint before backup: {exc}")

                backup_dir = os.path.join(os.path.dirname(os.path.abspath(self.DB_PATH)) or "brain_data", "db_backups")
                os.makedirs(backup_dir, exist_ok=True)
                ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
                backup_path = os.path.join(backup_dir, f"quantex_trades_{ts}.db")
                shutil.copy2(self.DB_PATH, backup_path)

                backups = sorted(
                    [f for f in os.listdir(backup_dir) if f.startswith("quantex_trades_")])
                while len(backups) > max_backups:
                    os.remove(os.path.join(backup_dir, backups.pop(0)))

            log.info(f"TradeDatabase: backup created at {backup_path} "
                     f"({len(backups)}/{max_backups} kept)")
            return backup_path
        except Exception as exc:
            log.warning(f"TradeDatabase backup_rotate: {exc}")
            return None

    # ── Phase E+ : CSV export ────────────────────────────────────────
    def export_csv(self, path_prefix: str = "brain_data/export") -> dict:
        """
        Export both tables to CSV — useful for opening in a spreadsheet
        on a phone, or attaching to an AI review conversation.
        """
        if not self._conn:
            return {"success": False, "error": "no connection"}
        try:
            import csv as csv_module
            paths = {}
            # STAGE V FIX (Finding #8): this method previously read
            # self._conn without self._lock -- every other method that
            # touches the connection acquires it first, per this class's
            # own documented reasoning ("check_same_thread=False does
            # NOT make concurrent access safe"). A dashboard-triggered
            # export happening at the same moment as a live trade
            # write was a real, if narrow, race window. Fixed by
            # wrapping the whole read in the same lock every other
            # method uses.
            with self._lock:
                for table in ("trades", "signals"):
                    cur = self._conn.cursor()
                    cur.execute(f"SELECT * FROM {table}")
                    rows = cur.fetchall()
                    cols = [d[0] for d in cur.description]
                    out_path = f"{path_prefix}_{table}.csv"
                    with open(out_path, "w", newline="") as f:
                        writer = csv_module.writer(f)
                        writer.writerow(cols)
                        writer.writerows(rows)
                    paths[table] = out_path
            log.info(f"TradeDatabase: exported to CSV — {paths}")
            return {"success": True, "paths": paths}
        except Exception as exc:
            log.warning(f"TradeDatabase export_csv: {exc}")
            return {"success": False, "error": str(exc)}

    # ── Phase E+ : corruption recovery ──────────────────────────────
    def check_integrity(self) -> dict:
        """
        SQLite has a built-in integrity_check pragma. Run periodically
        (e.g. on startup) to detect corruption before it causes silent
        data loss. If corrupted, attempts recovery from the most recent
        backup automatically.
        """
        if not self._conn:
            return {"status": "no_connection"}
        try:
            # STAGE V FIX (Finding #8): previously read self._conn
            # without self._lock, same gap as export_csv() above. Lock
            # is released BEFORE calling _attempt_recovery() below,
            # deliberately -- _attempt_recovery() acquires the same
            # (non-reentrant) threading.Lock itself, so holding it
            # across that call would deadlock the very recovery path
            # this integrity check exists to trigger.
            with self._lock:
                cur = self._conn.cursor()
                cur.execute("PRAGMA integrity_check")
                result = cur.fetchone()[0]
            if result == "ok":
                return {"status": "ok"}

            log.error(f"TradeDatabase: CORRUPTION DETECTED — {result}")
            recovered = self._attempt_recovery()
            return {"status": "corrupted", "detail": result,
                    "recovery_attempted": True, "recovery_success": recovered}
        except Exception as exc:
            log.warning(f"TradeDatabase check_integrity: {exc}")
            return {"status": "check_failed", "error": str(exc)}

    def _attempt_recovery(self) -> bool:
        """
        Restore from the most recent backup if the live DB is corrupted.

        Phase F fix: also removes stale -wal and -shm sidecar files.
        If the corrupted database's WAL file is left behind, SQLite
        will try to replay those old (corrupted-era) transactions
        against the freshly-restored backup on next open — which can
        re-corrupt the very database recovery just fixed. The lock
        ensures recovery can't race with an in-flight write.
        """
        try:
            import shutil
            backup_dir = os.path.join(os.path.dirname(os.path.abspath(self.DB_PATH)) or "brain_data", "db_backups")
            if not os.path.isdir(backup_dir):
                return False
            backups = sorted(
                [f for f in os.listdir(backup_dir) if f.startswith("quantex_trades_")])
            if not backups:
                return False
            latest = os.path.join(backup_dir, backups[-1])
            with self._lock:
                self.close()
                corrupted_path = self.DB_PATH + ".corrupted"
                # Clean up stale WAL/SHM sidecars for the corrupted file
                # before moving it aside — they belong to its transaction
                # history, not the backup we're about to restore.
                for suffix in ("-wal", "-shm"):
                    stale = self.DB_PATH + suffix
                    if os.path.exists(stale):
                        try: os.remove(stale)
                        except OSError: pass
                if os.path.exists(self.DB_PATH):
                    shutil.move(self.DB_PATH, corrupted_path)
                shutil.copy2(latest, self.DB_PATH)
                self._connect()
            log.warning(f"TradeDatabase: recovered from backup {latest} "
                       f"(corrupted file saved as {corrupted_path})")
            return True
        except Exception as exc:
            log.error(f"TradeDatabase recovery failed: {exc}")
            return False


# ═══════════════════════════════════════════════════════════════════════
# §E2  EXECUTION SIMULATOR
#      3 realism modes: Optimistic / Normal / Stress
#      Models latency + slippage + spread so backtest numbers aren't
#      artificially perfect ("entry at exactly 67000" never happens live)
# ═══════════════════════════════════════════════════════════════════════
class ExecutionSimulator:
    """
    Paper-execution realism model: latency + slippage on top of the signal
    price. Three tiers:

    OPTIMISTIC - 0.1s latency, minimal slippage (best-case / low-vol)
    NORMAL     - 2s latency, moderate slippage (realistic default)
    STRESS     - 5s latency, high slippage (volatile / thin liquidity)

    UNITS (RC2, audit F-04) -- every quantity is named for what it is:
      atr_fraction / `atr_pct` argument : ATR as a FRACTION of price
                                          (ATR14/close; 0.002 == 0.2%).
                                          NOT the unitless ATR/ATR-average
                                          ratio (`atr_ratio`).
      base_slippage_pct                 : PERCENT of the basis price
                                          (0.03 == 0.03%); covers the
                                          half-spread + minimum impact.
      atr_slippage_mult                 : slippage as a multiple of ATR
                                          (0.15 == 15% of one ATR).
      slippage_pct (result)             : PERCENT of the basis price.
      slippage_pct = (base_slippage_pct
                      + atr_fraction * atr_slippage_mult * 100) * jitter
      Example (normal mode, jitter 1): price 50 000, ATR 0.2% ->
      (0.03 + 0.002*0.15*100) = 0.06% -> a BUY fills 30.0 above its basis.
      Higher volatility -> higher cost; zero volatility leaves the base cost.

    FILL MODEL
      zero delay      : basis = the signal price; fill = basis adversely
                        moved by slippage_pct (BUY pays more, SELL gets less).
      entry delay     : requires an OBSERVED price at the effective fill time
                        (`future_price`: one fresh read-only data request
                        made after waiting the mode's latency). basis = that
                        observed price; the same adverse slippage is applied
                        on top of it. If delay is requested and no valid
                        observation exists the fill is REFUSED
                        (ExecutionSimulationError) -- the signal price is
                        never silently substituted.
      Fees are NOT charged here: the caller charges `bt_commission` on the
      fill notional exactly once (slippage is embedded in the fill price,
      fees are separate -> no double counting, none omitted).

    LIMITATIONS (honest): latency values are model parameters, not measured
    exchange latency; the observation is one price sample, not an order-book
    walk; no partial fills/queue position; jitter is random (pass `jitter`
    for deterministic runs); offline replay has no observation, so delayed
    entries are refused there rather than guessed.
    """

    MODES = {
        "optimistic": {"latency_sec": 0.1, "base_slippage_pct": 0.01, "atr_slippage_mult": 0.05},
        "normal":     {"latency_sec": 2.0, "base_slippage_pct": 0.03, "atr_slippage_mult": 0.15},
        "stress":     {"latency_sec": 5.0, "base_slippage_pct": 0.08, "atr_slippage_mult": 0.35},
    }
    # A post-delay price further than this from the signal price is treated
    # as bad data (wrong units/symbol/stale feed), not as market movement.
    MAX_DELAY_MOVE_PCT = 10.0

    def __init__(self, mode: str = "normal"):
        self.mode = mode if mode in self.MODES else "normal"
        self._fill_log: List[dict] = []
        self._path = state_path("brain_data/execution_simulator.json")
        os.makedirs(os.path.dirname(os.path.abspath(self._path)) or "brain_data", exist_ok=True)

    def set_mode(self, mode: str):
        if mode in self.MODES:
            self.mode = mode
            log.info(f"ExecutionSimulator: mode set to {mode.upper()}")

    @staticmethod
    def _finite(x) -> bool:
        try:
            return bool(np.isfinite(float(x)))
        except (TypeError, ValueError):
            return False

    def simulate_fill(self, intended_price: float, direction: int,
                      atr_pct: float = 0.01,
                      future_price: Optional[float] = None,
                      delayed: bool = False,
                      jitter: Optional[float] = None) -> dict:
        """
        Simulate a fill. direction: 1 BUY / -1 SELL.
        atr_pct: ATR as a FRACTION of price (see class docstring).
        future_price: observed price at the effective fill time (entry delay).
        delayed: True if an entry delay is being simulated -> future_price is
            then REQUIRED.
        jitter: multiplier on the cost; None = random U(0.7, 1.3).
        Raises ExecutionSimulationError instead of ever returning an
        ideal/zero-cost fill.
        """
        params  = self.MODES[self.mode]
        latency = params["latency_sec"]
        signal_time = datetime.utcnow().isoformat()

        if not self._finite(intended_price) or float(intended_price) <= 0:
            raise ExecutionSimulationError(f"intended_price={intended_price!r} is not a positive finite number")
        intended_price = float(intended_price)
        if direction not in (1, -1):
            raise ExecutionSimulationError(f"direction={direction!r} must be 1 (BUY) or -1 (SELL)")
        if not self._finite(atr_pct) or not (0.0 <= float(atr_pct) <= 1.0):
            raise ExecutionSimulationError(
                f"atr_pct={atr_pct!r} must be ATR/price as a fraction in [0, 1] "
                f"(0.002 == 0.2%); it is not the ATR/ATR-average ratio")
        atr_fraction = float(atr_pct)
        if delayed and future_price is None:
            raise ExecutionSimulationError(
                "entry delay requested but no post-delay price observation was "
                "supplied; refusing to fall back to the signal price")
        move_pct = None
        if future_price is not None:
            if not self._finite(future_price) or float(future_price) <= 0:
                raise ExecutionSimulationError(f"future_price={future_price!r} is not a positive finite number")
            future_price = float(future_price)
            move_pct = (future_price - intended_price) / intended_price * 100.0
            if abs(move_pct) > self.MAX_DELAY_MOVE_PCT:
                raise ExecutionSimulationError(
                    f"post-delay price {future_price} is {move_pct:+.2f}% from the signal "
                    f"price {intended_price} (limit +/-{self.MAX_DELAY_MOVE_PCT}%): treating as bad data")
        if jitter is None:
            jitter = float(np.random.uniform(0.7, 1.3))
        elif not self._finite(jitter) or float(jitter) <= 0:
            raise ExecutionSimulationError(f"jitter={jitter!r} must be a positive finite number")
        jitter = float(jitter)

        basis = future_price if future_price is not None else intended_price
        base_slip = params["base_slippage_pct"]                                  # percent
        vol_slip  = atr_fraction * params["atr_slippage_mult"] * 100.0           # percent
        total_slip_pct = (base_slip + vol_slip) * jitter

        # Slippage always works AGAINST the trader
        if direction == 1:
            fill_price = basis * (1 + total_slip_pct / 100)
        else:
            fill_price = basis * (1 - total_slip_pct / 100)

        result = {
            "fill_price":     round(fill_price, 6),
            "intended_price": round(intended_price, 6),
            "basis_price":    round(basis, 6),
            "fill_basis":     "observed_after_delay" if future_price is not None else "signal_price",
            "slippage_pct":   round(total_slip_pct, 4),
            "base_slippage_pct":       round(base_slip * jitter, 4),
            "volatility_slippage_pct": round(vol_slip * jitter, 4),
            "atr_fraction":   atr_fraction,
            "jitter":         round(jitter, 4),
            "latency_sec":    latency,
            "mode":           self.mode,
            "signal_time":    signal_time,
            "entry_delay_seconds": latency,
            "price_change_during_delay":     (round(future_price - intended_price, 6)
                                              if future_price is not None else None),
            "price_change_pct_during_delay": (round(move_pct, 4) if move_pct is not None else None),
        }
        self._fill_log.append(result)
        if len(self._fill_log) > 500:
            self._fill_log = self._fill_log[-500:]
        return result

    def get_latency(self) -> float:
        """Returns the latency to simulate (caller decides whether to actually sleep)."""
        return self.MODES[self.mode]["latency_sec"]

    def status(self) -> dict:
        if not self._fill_log:
            return {"mode": self.mode, "n_fills": 0, "avg_slippage_pct": 0.0}
        avg_slip = float(np.mean([f["slippage_pct"] for f in self._fill_log]))
        return {"mode": self.mode, "n_fills": len(self._fill_log),
                "avg_slippage_pct": round(avg_slip, 4)}

    def compare_modes(self, intended_price: float, direction: int,
                      atr_pct: float = 0.01) -> dict:
        """Show what fill would look like under all 3 modes side by side."""
        original_mode = self.mode
        comparison = {}
        for mode in self.MODES:
            self.mode = mode
            comparison[mode] = self.simulate_fill(intended_price, direction, atr_pct)
        self.mode = original_mode
        return comparison


# ═══════════════════════════════════════════════════════════════════════
# §E7  SYSTEM HEALTH CONTROLLER
#      Composite health score combining Calibration + Drift + Performance
#      into ONE number — rather than checking 3 separate systems manually
# ═══════════════════════════════════════════════════════════════════════
class SystemHealthController:
    """
    Phase A-D already has DrawdownGuardian, MarketDriftEngine, and
    ProbabilityCalibrator — but they operate independently. This combines
    their signals into one composite Health Score 0-100:

      Calibration component (35%) — is confidence still trustworthy?
      Drift component       (35%) — has the market structure changed?
      Performance component (30%) — is recent win rate holding up?

    Health Score < 60 → auto-pause recommendation (configurable threshold).
    This is the single number the autonomous loop checks before continuing
    to trade, rather than querying 3 separate engines every candle.
    """

    PAUSE_THRESHOLD = 60.0
    WEIGHTS = {"calibration": 0.35, "drift": 0.35, "performance": 0.30}

    def __init__(self):
        self._history: List[dict] = []
        self._paused = False
        self._pause_reason = ""
        self._path = state_path("brain_data/system_health.json")
        os.makedirs(os.path.dirname(os.path.abspath(self._path)) or "brain_data", exist_ok=True)
        self._load()

    def compute(self, calibrator: Optional["ProbabilityCalibrator"],
               drift_engine: Optional["MarketDriftEngine"],
               recent_trades: List[dict]) -> dict:
        """
        Compute composite health score from the 3 components.
        recent_trades: list of {"outcome": 0/1} dicts, most recent last.
        """
        # ── Calibration component ────────────────────────────────────
        if calibrator and calibrator.trained:
            brier_gap = abs(calibrator.brier_raw - calibrator.brier_cal)
            base_cal_score = float(np.clip(100 - calibrator.brier_cal * 200, 0, 100))
            # A good calibrated score can happen by coincidence even if
            # the calibrator itself barely improved anything. Reward a
            # real improvement gap (calibration is demonstrably doing
            # useful work), lightly penalize a near-zero or negative
            # gap (calibrator isn't earning its keep, less trustworthy
            # even if the raw calibrated number looks fine).
            improvement_bonus = float(np.clip(brier_gap * 40, -5, 10))
            cal_score = float(np.clip(base_cal_score + improvement_bonus, 0, 100))
        else:
            cal_score = 50.0   # neutral if not yet trained

        # ── Drift component ──────────────────────────────────────────
        if drift_engine:
            if drift_engine.is_frozen():
                drift_score = 10.0   # frozen = severe problem
            else:
                ds = drift_engine.status()
                # More baseline features checked recently = more confidence in score
                drift_score = 85.0 if ds.get("checks_run", 0) > 0 else 60.0
        else:
            drift_score = 50.0

        # ── Performance component (rolling win rate trend) ───────────
        if len(recent_trades) >= 10:
            recent_n  = min(50, len(recent_trades))
            recent_wr = float(np.mean([t["outcome"] for t in recent_trades[-recent_n:]]))
            # Compare recent half vs older half to detect degradation
            half = recent_n // 2
            if half >= 5:
                older_wr = float(np.mean([t["outcome"] for t in recent_trades[-recent_n:-half]]))
                newer_wr = float(np.mean([t["outcome"] for t in recent_trades[-half:]]))
                degradation = older_wr - newer_wr   # positive = getting worse
            else:
                degradation = 0.0
            perf_score = float(np.clip(recent_wr * 100 - max(degradation, 0) * 150, 0, 100))
        else:
            perf_score = 50.0   # neutral — not enough data yet

        composite = (self.WEIGHTS["calibration"] * cal_score +
                    self.WEIGHTS["drift"]        * drift_score +
                    self.WEIGHTS["performance"]  * perf_score)
        composite = float(np.clip(composite, 0, 100))

        should_pause = composite < self.PAUSE_THRESHOLD
        status = "RUNNING" if not should_pause else "PAUSE_RECOMMENDED"

        result = {
            "health_score":     round(composite, 1),
            "calibration_score":round(cal_score,  1),
            "drift_score":      round(drift_score, 1),
            "performance_score":round(perf_score,  1),
            "status":           status,
            "should_pause":     should_pause,
            "checked_at":       datetime.utcnow().isoformat(),
        }

        if should_pause and not self._paused:
            self._paused = True
            self._pause_reason = (f"Health score {composite:.1f} < {self.PAUSE_THRESHOLD} "
                                  f"(cal={cal_score:.0f} drift={drift_score:.0f} perf={perf_score:.0f})")
            log.warning(f"SystemHealth: PAUSE RECOMMENDED — {self._pause_reason}")
            result["emergency_alert"] = self._format_emergency_alert(
                composite, cal_score, drift_score, perf_score)
        elif not should_pause and self._paused:
            self._paused = False
            self._pause_reason = ""
            log.info("SystemHealth: recovered, pause lifted")

        self._history.append(result)
        if len(self._history) > 200:
            self._history = self._history[-200:]
        self._save()
        return result

    def _format_emergency_alert(self, composite: float, cal: float,
                                drift: float, perf: float) -> dict:
        """
        Phase E+: explicit emergency alert format — separate from
        normal logging so an automated notification layer (Telegram,
        dashboard banner) can detect and surface this distinctly from
        routine info/warning log lines.
        """
        # Identify the worst-performing component for the headline reason
        components = {"calibration": cal, "drift": drift, "performance": perf}
        worst = min(components, key=components.get)
        worst_score = components[worst]

        reason_map = {
            "performance": f"Win rate trend deteriorating (performance score {worst_score:.0f}/100)",
            "drift":       f"Market structure drift detected (drift score {worst_score:.0f}/100)",
            "calibration": f"Confidence calibration breaking down (calibration score {worst_score:.0f}/100)",
        }

        return {
            "headline":  "SYSTEM FAILURE DETECTED",
            "reason":    reason_map.get(worst, "Composite health score below threshold"),
            "health_score": round(composite, 1),
            "threshold": self.PAUSE_THRESHOLD,
            "action":    "PAUSE TRADING — review before resuming",
            "component_scores": {k: round(v,1) for k,v in components.items()},
            "triggered_at": datetime.utcnow().isoformat(),
        }

    def print_emergency_alert(self, alert: dict):
        sep = "!" * 56
        print(f"\n{sep}")
        print(f"  {alert['headline']}")
        print(sep)
        print(f"  Reason: {alert['reason']}")
        print(f"  Health Score: {alert['health_score']} (threshold: {alert['threshold']})")
        print(f"  Action: {alert['action']}")
        print(f"  Component scores: {alert['component_scores']}")
        print(f"{sep}\n")

    def is_paused(self) -> bool:
        return self._paused

    def status(self) -> dict:
        latest = self._history[-1] if self._history else {}
        return {"paused": self._paused, "pause_reason": self._pause_reason,
                "latest_score": latest.get("health_score"),
                "checks_run": len(self._history),
                "last_emergency_alert": latest.get("emergency_alert")}

    def _save(self):
        try:
            with open(self._path, "w") as f:
                json.dump({"paused": self._paused, "pause_reason": self._pause_reason,
                           "history": self._history[-20:]}, f, indent=2, default=str)
        except OSError: pass

    def _load(self):
        try:
            if os.path.exists(self._path):
                with open(self._path) as f: d = json.load(f)
                self._paused      = bool(d.get("paused", False))
                self._pause_reason= str(d.get("pause_reason", ""))
                self._history     = d.get("history", [])
        except Exception as _load_exc:
            log.debug(f"SystemHealthController: failed to load persisted state ({_load_exc}); continuing with defaults")


# ═══════════════════════════════════════════════════════════════════════
# §E11 EXPERIMENT TRACKER
#      Records every model/config change with before/after metrics
#      "After 20 upgrades you won't know what improved or damaged
#       performance" — this is the professional ML team practice that
#       prevents that exact problem.
# ═══════════════════════════════════════════════════════════════════════
class ExperimentTracker:
    """
    Every meaningful change to the system (threshold tweak, new specialist
    trained, config param changed) gets logged with a before/after metric
    snapshot. Without this, after many iterations nobody can answer
    "did that change 3 weeks ago actually help?"

    Works alongside ModelRegistryManager (Phase D) — ModelRegistry tracks
    MODEL versions, ExperimentTracker tracks the human DECISION context
    around config/threshold changes that aren't necessarily new models.
    """

    MAX_EXPERIMENTS = 200

    def __init__(self):
        self._experiments: List[dict] = []
        self._path = state_path("brain_data/experiment_log.json")
        os.makedirs(os.path.dirname(os.path.abspath(self._path)) or "brain_data", exist_ok=True)
        self._load()

    def log_experiment(self, change_description: str,
                       before_metrics: dict, config_snapshot: Optional[dict] = None) -> str:
        """
        Call when making a deliberate change (threshold, config, retrain
        trigger). Returns experiment_id — call close_experiment() later
        with after_metrics once enough trades have accumulated to judge it.

        STAGE V (paper-trading readiness infrastructure): config_snapshot
        is now hashed automatically (config_hash) so two experiments can
        be checked for whether they actually ran under identical
        configuration -- a reproducibility guarantee this class
        previously left to the caller to track by eye.
        """
        exp_id = f"exp_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}"
        snap = config_snapshot or {}
        config_hash = hashlib.sha256(
            json.dumps(snap, sort_keys=True, default=str).encode()
        ).hexdigest()[:16]
        entry = {
            "id": exp_id, "started_at": datetime.utcnow().isoformat(),
            "change_description": change_description,
            "before_metrics": before_metrics,
            "config_snapshot": snap, "config_hash": config_hash,
            "after_metrics": None, "verdict": None, "closed_at": None,
            "significance_test": None,
        }
        self._experiments.append(entry)
        if len(self._experiments) > self.MAX_EXPERIMENTS:
            self._experiments = self._experiments[-self.MAX_EXPERIMENTS:]
        self._save()
        log.info(f"ExperimentTracker: logged '{change_description}' as {exp_id} "
                f"(config_hash={config_hash})")
        return exp_id

    def close_experiment(self, exp_id: str, after_metrics: dict,
                         primary_metric: str = "win_rate") -> dict:
        """
        Compare before vs after on the primary metric and record a
        verdict: KEEP (improved), REVERT (worse), NEUTRAL (no
        meaningful change).

        STAGE V FIX (paper-trading readiness infrastructure): previously
        a bare "delta > 1.0 / < -1.0 percentage points" comparison with
        no significance test — the same systemic gap already fixed in
        WalkForwardValidationEngine, Backtester, and ShadowValidationEngine.
        Now uses two_sample_significance() (Welch's t-test) when sample
        sizes are available (before_metrics/after_metrics should include
        an "n_trades" key), and only returns KEEP/REVERT when the
        difference is both directionally consistent with the old
        threshold AND statistically significant (p<0.05). Falls back to
        the legacy threshold-only behavior (clearly labelled) if sample
        sizes aren't supplied, rather than silently pretending
        significance was checked when it wasn't.
        """
        for exp in self._experiments:
            if exp["id"] == exp_id:
                before_val = exp["before_metrics"].get(primary_metric)
                after_val  = after_metrics.get(primary_metric)
                before_n   = exp["before_metrics"].get("n_trades")
                after_n    = after_metrics.get("n_trades")

                sig_result = None
                if before_val is not None and after_val is not None:
                    delta = after_val - before_val
                    if before_n and after_n:
                        sig_result = two_sample_significance(
                            before_val, int(before_n), after_val, int(after_n))
                        if sig_result["status"] == "complete" and sig_result["significant"]:
                            verdict = "KEEP" if delta > 0 else "REVERT"
                        else:
                            verdict = "NEUTRAL"
                            if sig_result["status"] == "complete":
                                log.info(f"ExperimentTracker {exp_id}: delta={delta:+.2f} "
                                        f"but p={sig_result['p_value']} is not significant "
                                        f"-- recording NEUTRAL rather than trusting the raw delta")
                    else:
                        # Legacy path: no sample sizes supplied, cannot
                        # test significance. Clearly labelled as such
                        # rather than silently applying the same logic
                        # and implying it was statistically checked.
                        if delta > 1.0:   verdict = "KEEP"
                        elif delta < -1.0: verdict = "REVERT"
                        else:              verdict = "NEUTRAL"
                        log.warning(f"ExperimentTracker {exp_id}: no n_trades supplied in "
                                   f"before/after metrics -- verdict '{verdict}' is from the "
                                   f"legacy raw-threshold comparison, NOT significance-tested. "
                                   f"Include 'n_trades' in before_metrics/after_metrics for a "
                                   f"real test.")
                else:
                    delta, verdict = None, "INSUFFICIENT_DATA"

                exp["after_metrics"] = after_metrics
                exp["verdict"]       = verdict
                exp["delta"]         = delta
                exp["significance_test"] = sig_result
                exp["closed_at"]     = datetime.utcnow().isoformat()
                self._save()
                log.info(f"ExperimentTracker: {exp_id} closed | verdict={verdict} delta={delta} "
                        f"| significance={'tested' if sig_result else 'NOT tested (legacy path)'}")
                return exp
        return {"error": "experiment_id not found"}

    def history(self, n: int = 10) -> List[dict]:
        return self._experiments[-n:]

    def open_experiments(self) -> List[dict]:
        return [e for e in self._experiments if e["closed_at"] is None]

    def status(self) -> dict:
        closed = [e for e in self._experiments if e["closed_at"] is not None]
        kept   = sum(1 for e in closed if e["verdict"] == "KEEP")
        return {"total_experiments": len(self._experiments),
                "open": len(self.open_experiments()), "closed": len(closed),
                "kept": kept, "reverted": sum(1 for e in closed if e["verdict"]=="REVERT")}

    def _save(self):
        try:
            with open(self._path, "w") as f:
                json.dump(self._experiments, f, indent=2, default=str)
        except OSError: pass

    def _load(self):
        try:
            if os.path.exists(self._path):
                with open(self._path) as f:
                    self._experiments = json.load(f)
                log.info(f"ExperimentTracker loaded | {len(self._experiments)} experiments")
        except Exception as _load_exc:
            log.debug(f"ExperimentTracker: failed to load persisted state ({_load_exc}); continuing with defaults")


# ═══════════════════════════════════════════════════════════════════════
# §E-GATE  READINESS GATE
#      The final authority. Consolidates EVERY validation signal across
#      all phases into ONE verdict: READY_FOR_TESTNET or NOT_READY.
#      No more manually checking 5 separate reports.
# ═══════════════════════════════════════════════════════════════════════
class ReadinessGate:
    """
    Before this existed, knowing whether the system is "ready" required
    manually checking MonteCarloStressEngine (Phase C), Institutional-
    AnalyticsDashboard (Phase D), MarketDriftEngine (Phase D), and
    SystemHealthController (Phase E) separately. This combines all of
    them into one final verdict with specific reasons.

    Hard requirements (per the validated consensus across every review):
      - 300+ closed trades (statistical FLOOR, not sufficiency -- see
        STAGE V note below)
      - Statistically significant AND adequately powered expectancy
        (STAGE V: replaces "win rate > 55%" as the actual gating
        statistical criterion -- see Finding #3/#4)
      - Profit factor > 1.3
      - Max drawdown acceptable (< 15%)
      - Drift engine not frozen
      - System health score >= 60

    STAGE V NOTE (Finding #4): the original version of this gate used
    "n_trades >= 300 AND win_rate > 55%" as its statistical bar. Direct
    computation during the Stage V audit showed these two conditions
    can BOTH be satisfied simultaneously by a sample that produces
    p~=0.083 on its own significance test -- i.e. this gate could
    previously say READY_FOR_TESTNET for a result that fails the
    p<0.05 preference this project's own master spec states elsewhere.
    Root cause: n=300 was chosen as a nice round minimum, not derived
    from a power calculation, and win rate is the wrong statistic to
    gate on for a strategy with an asymmetric reward:risk ratio (see
    InstitutionalAnalyticsDashboard._significance_test). This class no
    longer treats MIN_TRADES as sufficient on its own -- it is a floor
    below which no statistical claim is even attempted, and the actual
    gating decision comes from the power-aware primary significance
    test in the analytics report.
    """

    MIN_TRADES        = 300     # floor only -- see STAGE V NOTE above
    MIN_PROFIT_FACTOR  = 1.3
    MAX_DRAWDOWN       = 15.0
    MIN_HEALTH_SCORE   = 60.0
    MIN_STATISTICAL_POWER = 0.80
    MAX_SIGNIFICANCE_P     = 0.05

    def evaluate(self, trade_db: "TradeDatabase",
                analytics_report: Optional[dict],
                drift_engine: Optional["MarketDriftEngine"],
                health_controller: Optional["SystemHealthController"],
                mc_result: Optional[dict] = None) -> dict:
        """
        Returns: {verdict, reasons_passed, reasons_failed, can_proceed}
        verdict is "READY_FOR_TESTNET" or "NOT_READY".
        """
        passed = []
        failed = []

        stats = trade_db.get_stats() if trade_db else {"total_trades_closed": 0}
        n_trades = stats.get("total_trades_closed", 0)
        if n_trades >= self.MIN_TRADES:
            passed.append(f"Trade count: {n_trades} >= {self.MIN_TRADES} "
                          f"(floor only -- see statistical significance check below)")
        else:
            failed.append(f"Trade count: {n_trades} < {self.MIN_TRADES} required (floor)")

        if analytics_report and analytics_report.get("status") == "complete":
            pf = analytics_report.get("profit_factor", 0)
            dd = analytics_report.get("max_drawdown_pct", 100)

            # ── STAGE V: power-aware statistical significance gate ──────
            # Replaces the old flat "win_rate >= 55%" check. Requires
            # BOTH p < 0.05 on the expectancy-vs-breakeven primary test
            # AND statistical power >= 0.80 for the observed effect
            # size -- a result can no longer pass this gate by landing
            # on a lucky trade count/win-rate combination that happens
            # to clear a fixed threshold without the sample actually
            # being large enough to trust.
            sig = analytics_report.get("significance_test", {})
            pt = sig.get("primary_test") if sig.get("status") == "complete" else None
            if pt is not None:
                p_val = pt.get("p_value", 1.0)
                power = pt.get("statistical_power", 0.0)
                sig_ok  = p_val < self.MAX_SIGNIFICANCE_P
                power_ok = power >= self.MIN_STATISTICAL_POWER
                if sig_ok and power_ok:
                    passed.append(
                        f"Statistical significance: expectancy significant "
                        f"(p={p_val:.4f} < {self.MAX_SIGNIFICANCE_P}) AND "
                        f"adequately powered ({power:.0%} >= {self.MIN_STATISTICAL_POWER:.0%})")
                elif sig_ok and not power_ok:
                    failed.append(
                        f"Statistical significance: p={p_val:.4f} clears "
                        f"{self.MAX_SIGNIFICANCE_P}, but power is only "
                        f"{power:.0%} (< {self.MIN_STATISTICAL_POWER:.0%}) -- "
                        f"more trades needed before this can be trusted, "
                        f"even though it looks significant today")
                else:
                    failed.append(
                        f"Statistical significance: expectancy NOT "
                        f"significant vs breakeven (p={p_val:.4f}, "
                        f"power={power:.0%})")
            else:
                failed.append("Statistical significance: primary test not "
                              "available in analytics report")

            if pf >= self.MIN_PROFIT_FACTOR:
                passed.append(f"Profit factor: {pf:.2f} >= {self.MIN_PROFIT_FACTOR}")
            else:
                failed.append(f"Profit factor: {pf:.2f} < {self.MIN_PROFIT_FACTOR} required")

            if dd <= self.MAX_DRAWDOWN:
                passed.append(f"Max drawdown: {dd:.1f}% <= {self.MAX_DRAWDOWN}%")
            else:
                failed.append(f"Max drawdown: {dd:.1f}% > {self.MAX_DRAWDOWN}% limit")
        else:
            failed.append("Analytics report not available — run --analytics first")

        if drift_engine:
            if not drift_engine.is_frozen():
                passed.append("Market drift: clear (not frozen)")
            else:
                failed.append(f"Market drift: FROZEN — {drift_engine._freeze_reason[:50]}")

        if health_controller:
            hs = health_controller.status()
            score = hs.get("latest_score")
            if score is not None and score >= self.MIN_HEALTH_SCORE:
                passed.append(f"System health: {score:.1f} >= {self.MIN_HEALTH_SCORE}")
            elif score is not None:
                failed.append(f"System health: {score:.1f} < {self.MIN_HEALTH_SCORE} required")
            else:
                failed.append("System health: not yet measured")

        if mc_result and mc_result.get("status") == "complete":
            if mc_result.get("all_passed"):
                passed.append("Monte Carlo stress test: all criteria passed")
            else:
                failed.append(f"Monte Carlo stress test: {len(mc_result.get('failed_tests',[]))} criteria failed")

        verdict = "READY_FOR_TESTNET" if not failed else "NOT_READY"

        return {
            "verdict": verdict, "can_proceed": verdict == "READY_FOR_TESTNET",
            "reasons_passed": passed, "reasons_failed": failed,
            "n_trades": n_trades, "evaluated_at": datetime.utcnow().isoformat(),
        }

    def print_verdict(self, result: dict):
        sep = "=" * 60
        print(f"\n{sep}")
        print("  QUANTEX READINESS GATE")
        print(sep)
        print(f"  VERDICT: {result['verdict']}")
        print(sep)
        if result["reasons_passed"]:
            print("  PASSED:")
            for r in result["reasons_passed"]: print(f"    OK  {r}")
        if result["reasons_failed"]:
            print("  FAILED:")
            for r in result["reasons_failed"]: print(f"    NO  {r}")
        print(sep)
        if result["can_proceed"]:
            print("  System may proceed to Binance Testnet for further validation.")
        else:
            print("  System is NOT ready. Address failed items above before proceeding.")
        print(f"{sep}\n")


# ═══════════════════════════════════════════════════════════════════════
# §E9  POCKETOPTION COMPATIBILITY ANALYZER
#      Binary options have fundamentally different EV math than spot
#      trading — fixed payout % regardless of move size. This computes
#      the one number that actually matters: at what payout % does the
#      calibrated win rate become profitable, per expiry duration.
# ═══════════════════════════════════════════════════════════════════════
class PocketOptionAnalyzer:
    """
    Spot trading: "how far did price move?" (R-multiple based)
    Binary options: "where is price after exactly N seconds?" (fixed payout)

    Break-even win rate formula for binary options:
      breakeven_wr = 1 / (1 + payout_fraction)

    Example: 80% payout → breakeven_wr = 1/(1+0.80) = 55.6%
    Below that win rate, the system loses money even with a "good" model.
    Above it, every percentage point of win rate above breakeven is
    pure edge.

    Tracks accuracy separately per expiry-equivalent timeframe (since
    the underlying model's predictive power genuinely differs by how
    far into the future it's predicting) — 30s/60s/5m comparison.
    """

    COMMON_PAYOUTS = [0.70, 0.75, 0.80, 0.85, 0.90]   # typical PocketOption range

    def breakeven_win_rate(self, payout_fraction: float) -> float:
        """Returns the win rate % needed to break even at this payout."""
        return round(1 / (1 + payout_fraction) * 100, 2)

    def expected_value(self, win_rate_pct: float, payout_fraction: float) -> float:
        """
        EV per $1 staked.
        Win: +payout_fraction. Loss: -1.0 (full stake lost, standard binary options).
        """
        wr = win_rate_pct / 100
        return round(wr * payout_fraction - (1 - wr) * 1.0, 4)

    def analyze_by_expiry(self, journal: "TradeJournalAI",
                          trade_db: Optional["TradeDatabase"] = None,
                          expiry_labels: Optional[Dict[str, Tuple[int,int]]] = None) -> dict:
        """
        Break down win rate by REAL holding-time bucket as an expiry
        proxy. Phase E+ upgrade: now uses TradeDatabase's actual
        time_open/time_close timestamps to compute genuine holding
        duration per trade, rather than the Phase E fallback (which
        honestly reported it could not segment without that data).

        A system that holds positions ~30s behaves like a 30s-expiry
        bet; this maps observed holding time to the closest expiry-
        equivalent bucket so 30s/60s/5m accuracy can be compared
        directly — exactly the question that determines the right
        expiry to use on PocketOption.

        expiry_labels: {"30s": (0,45), "60s": (45,120), "5m": (120,400)} in seconds
        Falls back to TradeJournalAI-only overall stats if trade_db is
        not supplied or has no holding-time data yet.
        """
        expiry_labels = expiry_labels or {
            "30s": (0, 45), "60s": (45, 120), "5m": (120, 400)}

        if trade_db is None:
            closed = [t for t in journal._journal if t.get("outcome") is not None]
            if len(closed) < 10:
                return {"status": "insufficient_data", "n_trades": len(closed)}
            wr = sum(t["outcome"] for t in closed) / max(len(closed), 1) * 100
            return self._build_single_bucket_report(closed, wr,
                "TradeDatabase not supplied — using overall stats (no expiry segmentation)")

        db_trades = trade_db.get_trades(limit=2000, closed_only=True)
        durations = []
        for t in db_trades:
            try:
                t_open  = datetime.fromisoformat(t["time_open"])
                t_close = datetime.fromisoformat(t["time_close"])
                holding_sec = (t_close - t_open).total_seconds()
                durations.append({
                    "holding_sec": holding_sec,
                    "won": 1 if str(t.get("result","")).upper() == "WIN" else 0,
                })
            except (ValueError, TypeError, KeyError):
                continue

        if len(durations) < 10:
            closed = [t for t in journal._journal if t.get("outcome") is not None]
            wr = sum(t["outcome"] for t in closed) / max(len(closed), 1) * 100 if closed else 0
            return self._build_single_bucket_report(closed, wr,
                f"Only {len(durations)} trades have valid holding-time data "
                f"in TradeDatabase — need 10+ per bucket for real segmentation")

        results = {}
        for label, (lo, hi) in expiry_labels.items():
            sub = [d for d in durations if lo <= d["holding_sec"] < hi]
            if len(sub) < 5:
                results[label] = {"n_trades": len(sub), "win_rate": None,
                                  "payout_analysis": {}, "status": "insufficient_data"}
                continue
            wr = sum(d["won"] for d in sub) / len(sub) * 100

            payout_table = {}
            for payout in self.COMMON_PAYOUTS:
                be_wr = self.breakeven_win_rate(payout)
                ev    = self.expected_value(wr, payout)
                payout_table[f"{payout:.0%}"] = {
                    "breakeven_wr": be_wr, "actual_wr": round(wr, 1),
                    "ev_per_dollar": ev, "profitable": wr > be_wr,
                }
            results[label] = {"n_trades": len(sub), "win_rate": round(wr,1),
                              "payout_analysis": payout_table, "status": "complete"}

        valid = {k: v for k, v in results.items() if v.get("status") == "complete"}
        best_expiry = (max(valid, key=lambda k: valid[k]["win_rate"])
                       if valid else None)

        return {
            "status": "complete", "n_trades": len(durations),
            "by_expiry": results,
            "best_expiry": best_expiry,
            "recommendation": (
                f"'{best_expiry}' shows the highest accuracy ({valid[best_expiry]['win_rate']}%) "
                f"among buckets with sufficient data — consider prioritizing this expiry"
                if best_expiry else
                "Insufficient trades per bucket yet — need 5+ trades in each expiry "
                "range for a real comparison"),
            "note": ("Real holding-time segmentation from TradeDatabase timestamps "
                    "(Phase E+ upgrade — previously this required data that did not "
                    "yet exist)."),
        }

    def _build_single_bucket_report(self, closed: list, wr: float, note: str) -> dict:
        payout_table = {}
        for payout in self.COMMON_PAYOUTS:
            be_wr = self.breakeven_win_rate(payout)
            ev    = self.expected_value(wr, payout)
            payout_table[f"{payout:.0%}"] = {
                "breakeven_wr": be_wr, "actual_wr": round(wr, 1),
                "ev_per_dollar": ev, "profitable": wr > be_wr}
        return {"status": "complete", "n_trades": len(closed),
                "by_expiry": {"overall": {"n_trades": len(closed), "win_rate": round(wr,1),
                              "payout_analysis": payout_table, "status": "complete"}},
                "best_expiry": None, "recommendation": "N/A — see note", "note": note}

    def print_report(self, report: dict):
        print("\n" + "=" * 56)
        print("  POCKETOPTION COMPATIBILITY ANALYSIS")
        print("=" * 56)
        if report.get("status") != "complete":
            print(f"  {report.get('status')}: need more trades")
            print("=" * 56 + "\n")
            return
        for label, data in report.get("by_expiry", {}).items():
            if data.get("status") == "insufficient_data":
                print(f"\n  Expiry-equivalent: {label} | n={data['n_trades']} | "
                     f"NOT ENOUGH DATA YET (need 5+)")
                continue
            print(f"\n  Expiry-equivalent: {label} | n={data['n_trades']} | WR={data['win_rate']}%")
            for payout, p in data["payout_analysis"].items():
                flag = "PROFITABLE" if p["profitable"] else "LOSING"
                print(f"    Payout {payout:<5} breakeven={p['breakeven_wr']}%  "
                      f"EV/$1={p['ev_per_dollar']:+.3f}  [{flag}]")
        if report.get("best_expiry"):
            print(f"\n  BEST EXPIRY: {report['best_expiry']}")
        print(f"  {report.get('recommendation','')}")
        print(f"\n  NOTE: {report.get('note','')}")
        print("=" * 56 + "\n")


# ═══════════════════════════════════════════════════════════════════════
# §E6  AI REVIEW AGENT
#      Formats performance data for external AI review.
#      STRICTLY analyst — never trader. Never issues buy/sell decisions.
#      Formalizes the exact manual workflow already used throughout
#      this project (copy-pasting reports between Claude/Gemini/DeepSeek).
# ═══════════════════════════════════════════════════════════════════════
class AIReviewAgent:
    """
    Architecture (strictly one-directional):
      QUANTEX → Performance Report (JSON) → External AI → Improvement
      Suggestions (read by human)

    NEVER: External AI → Trade Decision → QUANTEX execution.
    This boundary is enforced by design: this class only PRODUCES a
    report file. It has no method that could feed a response back into
    the trading pipeline. Reviewing the report and deciding what to do
    is always a human (or separate manual AI-chat) step.
    """

    def generate_report(self, trade_db: "TradeDatabase",
                        analytics_report: Optional[dict],
                        health_controller: Optional["SystemHealthController"],
                        readiness_result: Optional[dict],
                        experiment_tracker: Optional["ExperimentTracker"]) -> dict:
        """Build a clean, complete JSON report formatted for pasting into any AI chat."""
        stats = trade_db.get_stats() if trade_db else {}
        health = health_controller.status() if health_controller else {}
        experiments = experiment_tracker.history(5) if experiment_tracker else []

        report = {
            "report_type": "QUANTEX_PERFORMANCE_REVIEW_REQUEST",
            "generated_at": datetime.utcnow().isoformat(),
            "instructions_for_reviewing_ai": (
                "Act as an institutional quantitative researcher. Analyze this "
                "QUANTEX trading system performance report. Identify signs of "
                "overfitting, risk management problems, weak market conditions, "
                "and concrete improvements. Do NOT suggest specific trades — "
                "this is a system design review, not a trading signal request."
            ),
            "database_stats": stats,
            "analytics": analytics_report or {"status": "not_available"},
            "system_health": health,
            "recent_experiments": experiments,
            "readiness_verdict": readiness_result or {"status": "not_evaluated"},
        }
        return report

    def save_report(self, report: dict, path: str = "brain_data/ai_review_report.json"):
        try:
            with open(path, "w") as f:
                json.dump(report, f, indent=2, default=str)
            log.info(f"AIReviewAgent: report saved to {path}")
            return path
        except OSError as exc:
            log.warning(f"AIReviewAgent save: {exc}")
            return None

    def print_summary(self, report: dict):
        print("\n" + "=" * 56)
        print("  AI REVIEW REPORT — ready to paste into Claude/Gemini/etc.")
        print("=" * 56)
        print(f"  Generated: {report['generated_at'][:19]}")
        print(f"  Trades closed: {report['database_stats'].get('total_trades_closed','?')}")
        print(f"  Signals rejected: {report['database_stats'].get('total_rejected','?')} "
              f"({report['database_stats'].get('rejection_rate_pct','?')}%)")
        print(f"  System health: {report['system_health'].get('latest_score','?')}")
        print(f"  Readiness: {report['readiness_verdict'].get('verdict','not evaluated')}")
        print("  Full JSON saved — copy its contents to any AI for review.")
        print("=" * 56 + "\n")


# ═══════════════════════════════════════════════════════════════════════
# §E8  BROKER ADAPTER
#      Clean execution interface: Paper → Binance Testnet → Real
#      Prevents future rewriting when adding new broker integrations
# ═══════════════════════════════════════════════════════════════════════
class BrokerAdapter:
    """
    Abstract execution interface so swapping brokers never requires
    touching core trading logic. Three implementations:

      PaperBroker        — pure simulation (default, always safe)
      BinanceTestnetBroker — DISABLED in this paper-only release (see
                            PaperOnlyReleaseError) -- was: wraps existing
                            ExecutionEngine in testnet mode
      RealBroker          — NOT IMPLEMENTED, intentionally — this codebase
                            does not activate real-money execution; that
                            decision belongs to the human, made deliberately
                            outside of any automated phase build.
    """

    def __init__(self, mode: str = "paper", executor: Any = None):
        self.mode     = mode
        # PAPER-ONLY (P0 hardening): an attached executor is deliberately
        # NOT retained, so no code path in this class can ever call it.
        self._executor = None
        if executor is not None:
            log.warning("BrokerAdapter: executor argument ignored (paper-only release)")
        self._fills:  deque = deque(maxlen=1000)

    def place_order(self, symbol: str, side: str, size: float,
                    entry: float, stop: float, target: float) -> dict:
        """
        Unified order placement interface.
        Routes to the correct underlying implementation by mode.
        """
        if self.mode == "paper":
            return self._paper_fill(symbol, side, size, entry, stop, target)
        elif self.mode == "testnet":
            # PAPER-ONLY RELEASE FIX: previously delegated to
            # self._executor.place_bracket(...) -- safe only as long as
            # whatever executor happens to be attached is itself
            # dry_run-gated. Refusing unconditionally here, independent
            # of what executor is attached, means this mode cannot
            # submit a real/testnet order in this release even if a
            # non-standard executor object were passed in directly,
            # matching the existing "real" branch's own stub pattern
            # immediately below rather than trusting the attached object.
            return {"success": False,
                   "error": "Real/testnet execution is disabled in this "
                           "paper-only release."}
        elif self.mode == "real":
            return {"success": False,
                   "error": "RealBroker not implemented — real-money execution "
                           "requires deliberate manual activation outside this system"}
        else:
            return {"success": False, "error": f"Unknown broker mode: {self.mode}"}

    def _paper_fill(self, symbol, side, size, entry, stop, target) -> dict:
        if not isinstance(symbol, str) or not symbol.strip():
            return {"success": False, "error": "Invalid symbol"}
        if not isinstance(side, str) or side.strip().upper() not in ("BUY", "SELL"):
            return {"success": False, "error": f"Invalid order side: {side!r}"}
        for val, lbl in ((size, "size"), (entry, "entry"), (stop, "stop"), (target, "target")):
            if not is_valid_finite_number(val, strictly_positive=True):
                return {"success": False, "error": f"Invalid numeric {lbl}: {val!r}"}
        # F-06: the strategy's fill path. Same shared halt, same lock as
        # ExecutionEngine -- the fill record is created inside the gate.
        with PAPER_HALT.fill_gate() as allowed:
            if not allowed:
                return {"success": False, "error": PAPER_HALT.refusal_text()}
            result = {"success": True, "mode": "paper", "symbol": symbol, "side": side.strip(),
                      "size": float(size), "entry": float(entry), "stop": float(stop), "target": float(target),
                      "filled_at": datetime.utcnow().isoformat()}
            self._fills.append(result)
            return result

    def _testnet_fill(self, symbol, side, size, entry, stop, target) -> dict:
        """Refuses unconditionally. Touches no executor (none is retained)."""
        return {"success": False,
                "error": "Real/testnet execution is disabled in this paper-only release."}

    def set_mode(self, mode: str):
        """Only 'paper' may ever be selected. Any other mode is refused and
        the current mode is left unchanged."""
        if mode != "paper":
            log.critical(f"BrokerAdapter.set_mode({mode!r}) refused: paper-only release")
            raise PaperOnlyReleaseError(
                f"BrokerAdapter mode {mode!r} is disabled in this paper-only release.")
        self.mode = mode
        log.info("BrokerAdapter: mode set to paper")

    def emergency_kill(self, reason: str = "BrokerAdapter.emergency_kill() called"):
        """Halt ALL new simulated fills application-wide (shared PAPER_HALT)."""
        PAPER_HALT.activate("BrokerAdapter.emergency_kill", reason)

    def release_kill(self, reason: str = "BrokerAdapter.release_kill() called"):
        """Explicit, audited release of the shared halt."""
        PAPER_HALT.release("BrokerAdapter.release_kill", reason)

    def status(self) -> dict:
        return {"mode": self.mode, "n_fills": len(self._fills),
                "real_broker_available": False,
                "execution_halted": PAPER_HALT.halted}


# ═══════════════════════════════════════════════════════════════════════

# ═══════════════════════════════════════════════════════════════════════
# PHASE E+ — REFINEMENT LAYER (3 new classes per detailed review)
# SessionAnalyzer · ABTestingEngine · DailyReportScheduler
# ═══════════════════════════════════════════════════════════════════════

# ═══════════════════════════════════════════════════════════════════════
# §E+1  SESSION ANALYZER
#      Formalizes Asian/London/New York session performance tracking
#      Especially relevant for 1-minute trading where session liquidity
#      and volatility characteristics differ sharply.
# ═══════════════════════════════════════════════════════════════════════
class SessionAnalyzer:
    """
    Market sessions (UTC hours) have genuinely different character:
      Asian        00:00-08:00 — lower liquidity, tighter ranges
      London       08:00-16:00 — highest volume, strong trends
      New York     13:00-21:00 — high volatility, news-driven
      London/NY overlap 13:00-16:00 — highest liquidity window

    Tracks win rate per session from TradeDatabase and can recommend
    suppressing (reducing size, not necessarily blocking) sessions
    where the system has a demonstrated poor track record.
    """

    SESSIONS = {
        "asian":        (0, 8),
        "london":       (8, 16),
        "new_york":     (13, 21),
        "london_ny_overlap": (13, 16),
    }
    MIN_TRADES_PER_SESSION = 10
    WEAK_SESSION_WR_THRESHOLD = 45.0   # below this = recommend suppression

    def analyze(self, trade_db: "TradeDatabase") -> dict:
        """Win rate breakdown by session from real trade timestamps."""
        trades = trade_db.get_trades(limit=2000, closed_only=True) if trade_db else []
        if len(trades) < self.MIN_TRADES_PER_SESSION:
            return {"status": "insufficient_data", "n_trades": len(trades)}

        session_stats: Dict[str, dict] = {s: {"n":0,"wins":0} for s in self.SESSIONS}
        for t in trades:
            try:
                hour = datetime.fromisoformat(t["time_open"]).hour
            except (ValueError, TypeError, KeyError):
                continue
            won = 1 if str(t.get("result","")).upper() == "WIN" else 0
            for session, (lo, hi) in self.SESSIONS.items():
                in_session = (lo <= hour < hi) if lo < hi else (hour >= lo or hour < hi)
                if in_session:
                    session_stats[session]["n"]    += 1
                    session_stats[session]["wins"] += won

        breakdown = {}
        weak_sessions = []
        for session, stats in session_stats.items():
            if stats["n"] < self.MIN_TRADES_PER_SESSION:
                breakdown[session] = {"n": stats["n"], "win_rate": None,
                                      "status": "insufficient_data"}
                continue
            wr = stats["wins"] / stats["n"] * 100
            breakdown[session] = {"n": stats["n"], "win_rate": round(wr, 1),
                                  "status": "complete"}
            if wr < self.WEAK_SESSION_WR_THRESHOLD:
                weak_sessions.append(session)

        valid = {k:v for k,v in breakdown.items() if v["status"]=="complete"}
        best_session = max(valid, key=lambda k: valid[k]["win_rate"]) if valid else None

        return {
            "status": "complete", "n_trades": len(trades),
            "by_session": breakdown, "best_session": best_session,
            "weak_sessions": weak_sessions,
            "recommendation": (
                f"Consider reducing size during: {', '.join(weak_sessions)}"
                if weak_sessions else
                "No session shows a statistically weak track record yet"),
        }

    def current_session(self, now: Optional[datetime] = None) -> List[str]:
        """Which session(s) are active right now (UTC)."""
        now = now or datetime.utcnow()
        hour = now.hour
        active = []
        for session, (lo, hi) in self.SESSIONS.items():
            in_session = (lo <= hour < hi) if lo < hi else (hour >= lo or hour < hi)
            if in_session:
                active.append(session)
        return active

    def session_size_multiplier(self, breakdown: dict, now: Optional[datetime] = None) -> float:
        """
        Returns a size multiplier (0.5-1.0) based on whether the current
        session is in the weak_sessions list from the latest analysis.
        """
        if not breakdown or breakdown.get("status") != "complete":
            return 1.0
        active = self.current_session(now)
        weak = set(breakdown.get("weak_sessions", []))
        if any(s in weak for s in active):
            return 0.5
        return 1.0

    def print_report(self, report: dict):
        print("\n" + "=" * 56)
        print("  SESSION PERFORMANCE ANALYSIS")
        print("=" * 56)
        if report.get("status") != "complete":
            print(f"  {report.get('status')}")
            print("=" * 56 + "\n")
            return
        for session, stats in report.get("by_session", {}).items():
            if stats["status"] == "insufficient_data":
                print(f"  {session:<20} n={stats['n']:<4} not enough data yet")
            else:
                flag = " [WEAK]" if session in report.get("weak_sessions",[]) else ""
                print(f"  {session:<20} n={stats['n']:<4} WR={stats['win_rate']:>5.1f}%{flag}")
        print("-" * 56)
        print(f"  Best session: {report.get('best_session')}")
        print(f"  {report.get('recommendation','')}")
        print("=" * 56 + "\n")


# ═══════════════════════════════════════════════════════════════════════
# §E+2  A/B TESTING ENGINE
#      Compares two strategy configurations against the same historical
#      data — Strategy A (current) vs Strategy B (modified) — winner
#      determined statistically, not by gut feeling.
# ═══════════════════════════════════════════════════════════════════════
class ABTestingEngine:
    """
    Runs two full backtests over the SAME historical window with two
    different CONFIG dicts, then compares results statistically. This
    avoids the complexity/risk of running two live pipelines in
    parallel — the comparison is done on identical historical data so
    differences are attributable to the config change, not market luck.

    Use case: "I want to try min_confidence=70 instead of 65 — did that
    actually help?" Run both through ABTestingEngine before committing.
    """

    def run_comparison(self, df: pd.DataFrame,
                       config_a: dict, config_b: dict,
                       pipeline_fn_a: Any, pipeline_fn_b: Any,
                       backtester: "Backtester",
                       initial_equity: float = 10000.0,
                       label_a: str = "Strategy A (current)",
                       label_b: str = "Strategy B (modified)") -> dict:
        """
        pipeline_fn_a/b: callables that run signal generation under each
        config (typically a partial/closure around _run_pipeline bound
        to a QuantexUltimate instance configured with config_a/b).
        """
        result_a = backtester.run(df, pipeline_fn_a, initial_equity)
        result_b = backtester.run(df, pipeline_fn_b, initial_equity)

        def _summarize(result, label):
            trades = result.trades
            n = len(trades)
            wr = sum(t.get("won",False) for t in trades) / max(n,1) * 100
            total_pnl = sum(t.get("pnl_usd",0) for t in trades)
            return {"label": label, "n_trades": n, "win_rate": round(wr,1),
                   "total_pnl": round(total_pnl,2),
                   "degradation_score": getattr(result, "degradation_score", 0)}

        summary_a = _summarize(result_a, label_a)
        summary_b = _summarize(result_b, label_b)

        # Winner determination: higher win rate AND positive PnL wins;
        # if ambiguous (one better WR, other better PnL), flag as MIXED
        a_better_wr  = summary_a["win_rate"]  > summary_b["win_rate"]
        a_better_pnl = summary_a["total_pnl"] > summary_b["total_pnl"]
        if a_better_wr and a_better_pnl:
            winner = label_a
        elif (not a_better_wr) and (not a_better_pnl):
            winner = label_b
        else:
            winner = "MIXED — win rate and PnL disagree, inspect manually"

        return {
            "status": "complete",
            "strategy_a": summary_a, "strategy_b": summary_b,
            "winner": winner,
            "config_diff": self._diff_configs(config_a, config_b),
        }

    def _diff_configs(self, a: dict, b: dict) -> dict:
        diff = {}
        for k in set(list(a.keys()) + list(b.keys())):
            if a.get(k) != b.get(k):
                diff[k] = {"a": a.get(k), "b": b.get(k)}
        return diff

    def print_report(self, result: dict):
        print("\n" + "=" * 56)
        print("  A/B STRATEGY COMPARISON")
        print("=" * 56)
        if result.get("status") != "complete":
            print(f"  {result.get('status')}")
            print("=" * 56 + "\n")
            return
        a, b = result["strategy_a"], result["strategy_b"]
        print(f"  {a['label']:<28} {b['label']}")
        print(f"  Trades:    {a['n_trades']:<18} {b['n_trades']}")
        print(f"  Win Rate:  {a['win_rate']:<18}% {b['win_rate']}%")
        print(f"  Total PnL: {a['total_pnl']:<18} {b['total_pnl']}")
        print("-" * 56)
        print(f"  Config differences: {result.get('config_diff', {})}")
        print("-" * 56)
        print(f"  WINNER: {result['winner']}")
        print("=" * 56 + "\n")


# ═══════════════════════════════════════════════════════════════════════
# §E+3  DAILY REPORT SCHEDULER
#      Generates the exact report format requested: trades, win rate,
#      best regime, worst mistake, recommendation — once per day.
# ═══════════════════════════════════════════════════════════════════════
class DailyReportScheduler:
    """
    Automatically generates a daily summary so the user doesn't need to
    manually run --analytics every day. Tracks last_report_date and
    only triggers generation once per UTC calendar day, but can be
    forced on demand.
    """

    def __init__(self):
        self._last_report_date: Optional[str] = None
        self._reports: List[dict] = []
        self._path = state_path("brain_data/daily_reports.json")
        os.makedirs(os.path.dirname(os.path.abspath(self._path)) or "brain_data", exist_ok=True)
        self._load()

    def should_generate(self) -> bool:
        today = datetime.utcnow().date().isoformat()
        return self._last_report_date != today

    def generate(self, trade_db: "TradeDatabase",
                journal: "TradeJournalAI",
                health_ctrl: Optional["SystemHealthController"] = None) -> dict:
        """Build the daily report in the exact requested format."""
        today = datetime.utcnow().date().isoformat()
        stats = trade_db.get_stats() if trade_db else {}

        # Trades closed TODAY (best-effort filter on time_close date prefix)
        all_trades = trade_db.get_trades(limit=500, closed_only=True) if trade_db else []
        today_trades = [t for t in all_trades
                        if str(t.get("time_close",""))[:10] == today]

        n_today   = len(today_trades)
        wins_today= sum(1 for t in today_trades if str(t.get("result","")).upper()=="WIN")
        wr_today  = round(wins_today / max(n_today,1) * 100, 1) if n_today else None

        latest_journal_report = journal.latest_report() if journal else None
        best_regime = latest_journal_report.get("best_regime") if latest_journal_report else None

        failure_report = journal.failure_category_report() if journal else {"status":"insufficient_data"}
        worst_mistake = failure_report.get("dominant_category") if failure_report.get("status")=="complete" else None

        health_status = health_ctrl.status() if health_ctrl else {}

        recommendation = "Continue collecting data — not enough trades today for a specific recommendation."
        if n_today >= 5:
            if wr_today is not None and wr_today < 45:
                recommendation = "Today's win rate is below 45% — review recent signal quality before continuing."
            elif worst_mistake and worst_mistake != "unclassified":
                recommendation = f"Most common loss pattern is '{worst_mistake}' — see TradeJournalAI.root_cause_analysis() for specifics."
            else:
                recommendation = "No specific red flags today — continue collecting trades toward the 300-trade readiness threshold."

        report = {
            "date": today, "generated_at": datetime.utcnow().isoformat(),
            "trades_today": n_today, "wins_today": wins_today,
            "win_rate_today": wr_today,
            "total_trades_closed": stats.get("total_trades_closed", 0),
            "best_regime_overall": best_regime,
            "worst_mistake_pattern": worst_mistake,
            "system_health": health_status.get("latest_score"),
            "recommendation": recommendation,
        }

        self._last_report_date = today
        self._reports.append(report)
        if len(self._reports) > 90:
            self._reports = self._reports[-90:]
        self._save()
        return report

    def print_report(self, report: dict):
        print("\n" + "=" * 56)
        print(f"  QUANTEX DAILY REPORT — {report['date']}")
        print("=" * 56)
        print(f"  Trades today:       {report['trades_today']} "
              f"({report['wins_today']} wins"
              + (f", {report['win_rate_today']}% WR)" if report['win_rate_today'] is not None else ")"))
        print(f"  Total trades (all): {report['total_trades_closed']}")
        print(f"  Best regime:        {report.get('best_regime_overall','—')}")
        print(f"  Worst mistake:      {report.get('worst_mistake_pattern','—')}")
        print(f"  System health:      {report.get('system_health','—')}")
        print("-" * 56)
        print(f"  Recommendation: {report['recommendation']}")
        print("=" * 56 + "\n")

    def history(self, n: int = 7) -> List[dict]:
        return self._reports[-n:]

    def _save(self):
        try:
            with open(self._path, "w") as f:
                json.dump({"last_report_date": self._last_report_date,
                          "reports": self._reports[-30:]}, f, indent=2, default=str)
        except OSError: pass

    def _load(self):
        try:
            if os.path.exists(self._path):
                with open(self._path) as f: d = json.load(f)
                self._last_report_date = d.get("last_report_date")
                self._reports = d.get("reports", [])
        except Exception as _load_exc:
            log.debug(f"DailyReportScheduler: failed to load persisted state ({_load_exc}); continuing with defaults")


# ═══════════════════════════════════════════════════════════════════════
# §20  CLI ENTRY POINT
# ═══════════════════════════════════════════════════════════════════════
def _parse_args():
    p = argparse.ArgumentParser(
        prog="quantex_ultimate.py",
        description="QUANTEX Ultimate — Elite Quant Trading OS")
    p.add_argument("--check",    action="store_true", help="Health check only")
    p.add_argument("--status",   action="store_true", help="Show system status")
    p.add_argument("--demo",     action="store_true", help="Run one pipeline cycle")
    p.add_argument("--backtest", action="store_true", help="Run full backtester")
    p.add_argument("--retrain",  action="store_true", help="Force model retrain")
    p.add_argument("--reset",    action="store_true", help="Reset lockdowns")
    p.add_argument("--validate", action="store_true", help="Run Monte Carlo stress validation (Phase C)")
    p.add_argument("--analytics",action="store_true", help="Show Institutional Analytics Dashboard (Phase D)")
    p.add_argument("--readiness", action="store_true", help="Run Readiness Gate — testnet go/no-go verdict (Phase E)")
    p.add_argument("--ai-report", action="store_true", help="Generate AI Review report for external AI analysis (Phase E)")
    p.add_argument("--pocketoption", action="store_true", help="PocketOption binary options EV analysis (Phase E)")
    p.add_argument("--replay",    action="store_true", help="Strategy replay with regime breakdown (Phase E)")
    p.add_argument("--exec-mode", choices=["optimistic","normal","stress"], default="normal",
                    help="Execution realism mode for simulator (Phase E)")
    p.add_argument("--session-report", action="store_true", help="Asian/London/NY session performance breakdown (Phase E+)")
    p.add_argument("--daily-report",   action="store_true", help="Generate the daily summary report on demand (Phase E+)")
    p.add_argument("--failure-report", action="store_true", help="Structured failure category breakdown (Phase E+)")
    p.add_argument("--export-csv",     action="store_true", help="Export TradeDatabase to CSV files (Phase E+)")
    p.add_argument("--compare-versions", type=int, nargs=2, default=None, metavar=("V1","V2"),
                    help="Compare two model versions on identical historical data (Phase E+)")
    p.add_argument("--testnet",  action="store_true", help="Force Binance testnet mode")
    p.add_argument("--live",     action="store_true", help="Enable real execution (danger!)")
    p.add_argument("--asset",    type=str, default=None, help="Override asset e.g. ETH/USDT")
    p.add_argument("--tf",       type=str, default=None, help="Override timeframe e.g. 4h")
    p.add_argument("--equity",   type=float, default=None, help="Override initial equity")
    return p.parse_args()


def main():
    args = _parse_args()
    cfg  = CONFIG.copy()

    # PAPER-ONLY RELEASE: refuse flags that ask for real or exchange-testnet
    # execution up front, with a clear message, instead of printing a
    # "real money at risk" banner and failing later inside the engine.
    if args.live or args.testnet:
        flag = "--live" if args.live else "--testnet"
        print(f"\n  REFUSED: {flag} requests real/testnet execution, which is disabled in this "
              f"paper-only release.\n  This release uses public market data with fully "
              f"simulated execution only.\n", file=sys.stderr)
        sys.exit(2)
    cfg["execution_mode"] = args.exec_mode
    if args.asset:  cfg["asset"]          = args.asset
    if args.tf:     cfg["timeframe"]      = args.tf
    if args.equity: cfg["initial_equity"] = args.equity

    print(f"""
╔══════════════════════════════════════════════════════╗
║     QUANTEX ULTIMATE v1.0 — Elite Quant Trading OS  ║
╠══════════════════════════════════════════════════════╣
║  Asset:     {cfg['asset']:<16}                        ║
║  Timeframe: {cfg['timeframe']:<10}  Min grade: {cfg['min_grade']:<10}     ║
║  Mode:      {'DRY-RUN' if cfg['dry_run'] else ('TESTNET' if cfg['testnet'] else 'LIVE'):<16}                        ║
╚══════════════════════════════════════════════════════╝
""")

    # Health check mode
    if args.check:
        hc = HealthChecker()
        ok, report = hc.full_report()
        hc.print_report(report)
        sys.exit(0 if ok else 1)

    # Status mode (read-only, no startup needed)
    if args.status:
        bot = QuantexUltimate(cfg)
        bot.risk  = RiskManager(cfg)
        bot.brain = AdaptiveBrain()
        bot.run_status()
        return

    # Reset mode (read-only)
    if args.reset:
        bot = QuantexUltimate(cfg)
        bot.risk  = RiskManager(cfg)
        bot.gate  = ConsensusGate()
        bot.brain = AdaptiveBrain()
        bot.run_reset()
        return

    # Validate mode (Phase C — Monte Carlo stress test, read-only)
    if args.validate:
        bot = QuantexUltimate(cfg)
        bot.journal   = TradeJournalAI()
        bot.mc_stress = MonteCarloStressEngine()
        bot.run_validate()
        return

    # Analytics mode (Phase D — Institutional Dashboard, read-only)
    if args.analytics:
        bot = QuantexUltimate(cfg)
        bot.journal       = TradeJournalAI()
        bot.drift_engine  = MarketDriftEngine()
        bot.analytics_dash= InstitutionalAnalyticsDashboard()
        bot.model         = MetaModel(cfg.get("model_dir", "models"))
        bot.model.load()
        bot.risk          = RiskManager(cfg)
        bot.run_analytics()
        return

    # Readiness Gate mode (Phase E — testnet go/no-go verdict, read-only)
    if args.readiness:
        bot = QuantexUltimate(cfg)
        bot.trade_db       = TradeDatabase()
        bot.readiness_gate = ReadinessGate()
        bot.journal        = TradeJournalAI()
        bot.drift_engine   = MarketDriftEngine()
        bot.analytics_dash = InstitutionalAnalyticsDashboard()
        bot.health_ctrl    = SystemHealthController()
        bot.model          = MetaModel(cfg.get("model_dir", "models"))
        bot.model.load()
        bot.risk           = RiskManager(cfg)
        bot.run_readiness()
        return

    # AI Review report mode (Phase E — analyst-only report, read-only)
    if args.ai_report:
        bot = QuantexUltimate(cfg)
        bot.trade_db          = TradeDatabase()
        bot.ai_review         = AIReviewAgent()
        bot.journal           = TradeJournalAI()
        bot.drift_engine       = MarketDriftEngine()
        bot.analytics_dash     = InstitutionalAnalyticsDashboard()
        bot.health_ctrl        = SystemHealthController()
        bot.experiment_tracker = ExperimentTracker()
        bot.model              = MetaModel(cfg.get("model_dir", "models"))
        bot.model.load()
        bot.risk               = RiskManager(cfg)
        bot.run_ai_report()
        return

    # PocketOption analysis mode (Phase E+ — binary options EV, read-only)
    if args.pocketoption:
        bot = QuantexUltimate(cfg)
        bot.journal     = TradeJournalAI()
        bot.pocketoption= PocketOptionAnalyzer()
        bot.trade_db    = TradeDatabase()
        bot.run_pocketoption()
        return

    # Strategy replay mode (Phase E — regime-segmented backtest, read-only)
    if args.replay:
        bot = QuantexUltimate(cfg)
        try:
            bot.startup()
        except InsufficientTrainingDataError:
            # RS-1.1 Phase 4: message already logged inside startup();
            # preserves the CLI's original clean sys.exit(1), which the
            # bare `raise` would otherwise turn into a raw traceback.
            sys.exit(1)
        bot.run_replay()
        bot.shutdown()
        return

    # Session report mode (Phase E+ — Asian/London/NY breakdown, read-only)
    if args.session_report:
        bot = QuantexUltimate(cfg)
        bot.trade_db        = TradeDatabase()
        bot.session_analyzer= SessionAnalyzer()
        bot.run_session_report()
        return

    # Daily report mode (Phase E+ — force generate, read-only)
    if args.daily_report:
        bot = QuantexUltimate(cfg)
        bot.trade_db       = TradeDatabase()
        bot.journal        = TradeJournalAI()
        bot.health_ctrl    = SystemHealthController()
        bot.daily_scheduler= DailyReportScheduler()
        bot.run_daily_report()
        return

    # Failure category report mode (Phase E+, read-only)
    if args.failure_report:
        bot = QuantexUltimate(cfg)
        bot.journal = TradeJournalAI()
        bot.run_failure_report()
        return

    # CSV export mode (Phase E+, read-only)
    if args.export_csv:
        bot = QuantexUltimate(cfg)
        bot.trade_db = TradeDatabase()
        bot.run_export_csv()
        return

    # Model version comparison mode (Phase E+, read-only)
    if args.compare_versions:
        bot = QuantexUltimate(cfg)
        bot.model_registry = ModelRegistryManager(cfg.get("model_dir", "models"))
        bot.fetcher    = DataFetcher(cfg)
        bot.feat       = FeatureEngine()
        bot.regime     = RegimeEngine()
        bot.smc        = SMCEngine()
        bot.data_integrity = DataIntegrityEngine()
        bot.experiment_tracker = ExperimentTracker()
        v1, v2 = args.compare_versions
        bot.run_compare_versions(v1, v2)
        return

    # The default (no mode flag) is the legacy live loop: refuse it BEFORE any
    # startup work (no data fetch, no training) -- see LegacyLoopUnsupportedError.
    if not (args.demo or args.backtest or args.retrain):
        print("\n  REFUSED: running quantex_engine.py with no mode flag starts the legacy "
              "single-symbol live loop,\n  which has no closed-candle gate and is not "
              "supported in this release.\n  Start the paper scanner instead:\n"
              "      .venv\\Scripts\\python.exe app.py   (then open http://127.0.0.1:5000)\n"
              "  Offline analysis modes still work: --demo, --backtest, --retrain, --replay, "
              "--check, --status.\n", file=sys.stderr)
        sys.exit(2)

    # All other modes need full startup
    bot = QuantexUltimate(cfg)
    try:
        bot.startup()
    except InsufficientTrainingDataError:
        # RS-1.1 Phase 4: same rationale as the --replay branch above.
        sys.exit(1)

    if args.demo:
        bot.run_demo()
    elif args.backtest:
        bot.run_backtest()
    else:
        bot.run_retrain()


if __name__ == "__main__":
    main()
