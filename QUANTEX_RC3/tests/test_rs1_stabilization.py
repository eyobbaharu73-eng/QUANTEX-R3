"""
test_rs1_stabilization.py
======================================================================
RUNTIME STABILIZATION MILESTONE RS-1 — Regression Test Suite
======================================================================
Re-runnable version of every test performed while building RS-1.
Run after any future change to multi_symbol.py's worker lifecycle,
app.py's runtime-health route, or quantex_engine.py's DataFetcher.

Usage: python test_rs1_stabilization.py
Exits 0 on full pass, 1 on any failure.
"""
import sys, os, shutil, threading, time, datetime as dt

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_THIS_DIR)   # tests/ -> project root
sys.path.insert(0, _PROJECT_ROOT)
sys.path.insert(0, os.path.join(_PROJECT_ROOT, "stubs"))

import multi_symbol as ms
import quantex_engine as qe
import ccxt   # RS-1.1 Phase 8: needed for classification test exception types

FAILURES = []


def check(name, condition):
    status = "PASS" if condition else "FAIL"
    print(f"[{status}] {name}")
    if not condition:
        FAILURES.append(name)


def fresh_state():
    for d in ("brain_data", "state", "logs"):
        shutil.rmtree(d, ignore_errors=True)


class FakeCandleGate:
    def stats(self):
        return {}


def make_worker(symbol="TEST/USDT", **cfg_overrides):
    cfg = dict(worker_max_retries=3, worker_cooldown_base_sec=0.01,
               worker_cooldown_max_sec=1)
    cfg.update(cfg_overrides)
    return ms.SymbolWorker(symbol, cfg, FakeCandleGate())


# ── Task 1: SystemExit no longer kills the batch ───────────────────
def test_task1_systemexit_does_not_kill_batch():
    fresh_state()
    scanner = ms.MultiSymbolScanner(
        watchlist=["BTC/USDT", "ETH/USDT", "SOL/USDT", "XRP/USDT"],
        base_cfg={"asset": "BTC/USDT", "worker_max_retries": 2,
                  "worker_cooldown_base_sec": 0.01, "worker_cooldown_max_sec": 1},
        timeframe="5m")

    _orig = ms._construct_bot_thread_safe

    def flaky(cfg, **kwargs):
        if cfg.get("asset") == "ETH/USDT":
            raise SystemExit(1)

        class FakeBot:
            def startup(self): pass
            trade_db = journal = port_guardian = None
        return FakeBot()
    ms._construct_bot_thread_safe = flaky

    scanner._startup_all_workers()
    ms._construct_bot_thread_safe = _orig

    check("BTC/USDT (before failure) started successfully",
          scanner.workers["BTC/USDT"].status == ms.SymbolWorker.STATUS_WAITING)
    check("ETH/USDT (SystemExit) entered cooldown, not permanently lost",
          scanner.workers["ETH/USDT"].status == ms.SymbolWorker.STATUS_ERROR_COOLDOWN)
    check("SOL/USDT (after failure) still attempted and started",
          scanner.workers["SOL/USDT"].status == ms.SymbolWorker.STATUS_WAITING)
    check("XRP/USDT (after failure) still attempted and started",
          scanner.workers["XRP/USDT"].status == ms.SymbolWorker.STATUS_WAITING)


# ── Task 2: cooldown / backoff / permanent-failure lifecycle ───────
def test_task2_backoff_progression_and_permanent_failure():
    w = make_worker(worker_max_retries=3, worker_cooldown_base_sec=10,
                     worker_cooldown_max_sec=1000)
    _orig = ms._construct_bot_thread_safe
    ms._construct_bot_thread_safe = lambda cfg, **kwargs: (_ for _ in ()).throw(SystemExit(1))

    backoffs = []
    for _ in range(4):
        w.startup(None, None, None)
        if w.next_retry_at:
            backoffs.append(round((w.next_retry_at - dt.datetime.utcnow()).total_seconds()))
    ms._construct_bot_thread_safe = _orig

    check("worker reaches STATUS_ERROR_PERMANENT after exceeding max_retries",
          w.status == ms.SymbolWorker.STATUS_ERROR_PERMANENT)
    check("retry_count correctly counts 4 attempts (3 max + 1 that exceeded it)",
          w.retry_count == 4)
    check("backoff roughly doubles each attempt (10, 20, 40)",
          backoffs[:3] == [10, 20, 40])


def test_task2_successful_recovery_resets_state():
    w = make_worker()
    _orig = ms._construct_bot_thread_safe
    call = {"n": 0}

    def flaky(cfg, **kwargs):
        call["n"] += 1
        if call["n"] == 1:
            raise SystemExit(1)

        class FakeBot:
            def startup(self): pass
            trade_db = journal = port_guardian = None
        return FakeBot()
    ms._construct_bot_thread_safe = flaky

    w.startup(None, None, None)
    check("worker enters cooldown on first failure",
          w.status == ms.SymbolWorker.STATUS_ERROR_COOLDOWN)
    time.sleep(0.02)
    check("worker becomes retry-eligible once cooldown elapses", w.retry_ready())
    w.startup(None, None, None)
    check("successful retry fully resets: status back to WAITING",
          w.status == ms.SymbolWorker.STATUS_WAITING)
    check("successful retry fully resets: retry_count back to 0", w.retry_count == 0)
    check("successful retry fully resets: error cleared", w.error is None)
    ms._construct_bot_thread_safe = _orig


def test_task2_scanner_integration_retry_and_filter():
    fresh_state()
    scanner = ms.MultiSymbolScanner(
        watchlist=["BTC/USDT", "ETH/USDT", "SOL/USDT"],
        base_cfg={"asset": "BTC/USDT", "worker_max_retries": 3,
                  "worker_cooldown_base_sec": 0.01, "worker_cooldown_max_sec": 1},
        timeframe="5m")
    eth = scanner.workers["ETH/USDT"]
    eth._enter_cooldown(SystemExit(1), phase="startup")

    live = [s for s, w in scanner.workers.items()
            if w.status not in (ms.SymbolWorker.STATUS_ERROR,
                                ms.SymbolWorker.STATUS_ERROR_COOLDOWN,
                                ms.SymbolWorker.STATUS_ERROR_PERMANENT)]
    check("cooldown worker excluded from live_symbols", "ETH/USDT" not in live)

    time.sleep(0.02)
    _orig = ms._construct_bot_thread_safe

    def ok(cfg, **kwargs):
        class FakeBot:
            def startup(self): pass
            trade_db = journal = port_guardian = None
        return FakeBot()
    ms._construct_bot_thread_safe = ok
    scanner._retry_cooldown_workers()
    ms._construct_bot_thread_safe = _orig

    check("worker automatically rejoins after successful retry",
          eth.status == ms.SymbolWorker.STATUS_WAITING)


# ── Task 4: exchange diagnostics correctly discriminate causes ─────
def test_task4_diagnostics_distinguish_stale_from_cache_fallback():
    import pandas as pd
    fetcher = qe.DataFetcher({"exchange": "binance", "testnet": True,
                              "max_retries": 1, "retry_delay_sec": 0})

    def stale_but_fresh(symbol, timeframe, limit):
        idx = pd.date_range(end=pd.Timestamp.utcnow() - pd.Timedelta(hours=11.1),
                             periods=50, freq="5min", tz="UTC")
        return pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0,
                              "close": 1.0, "volume": 1.0}, index=idx)
    fetcher._raw_fetch = stale_but_fresh
    result = fetcher.fetch("BTC/USDT", "5m", 50)
    check("a genuinely stale-but-successfully-fetched candle batch is rejected",
          result is None)

    fetcher2 = qe.DataFetcher({"exchange": "binance", "testnet": False,
                               "max_retries": 1, "retry_delay_sec": 0})

    def fresh(symbol, timeframe, limit):
        idx = pd.date_range(end=pd.Timestamp.utcnow() - pd.Timedelta(minutes=2),
                             periods=50, freq="5min", tz="UTC")
        return pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0,
                              "close": 1.0, "volume": 1.0}, index=idx)
    fetcher2._raw_fetch = fresh
    fetcher2.fetch("ETH/USDT", "5m", 50)
    fetcher2._raw_fetch = lambda *a: (_ for _ in ()).throw(RuntimeError("network down"))
    result2 = fetcher2.fetch("ETH/USDT", "5m", 50)
    check("cache-fallback path still returns data when fresh fetch fails",
          result2 is not None)


# ── RS-1.1 Phase 1: timeframe-aware stale threshold ─────────────────
def _df_with_age(age_seconds, periods=60, freq="5min"):
    import pandas as pd
    idx = pd.date_range(end=pd.Timestamp.utcnow() - pd.Timedelta(seconds=age_seconds),
                         periods=periods, freq=freq, tz="UTC")
    return pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0,
                          "close": 1.0, "volume": 1.0}, index=idx)


def test_phase1_timeframe_aware_stale_threshold():
    # (timeframe, pandas freq, expected threshold seconds — must match
    # DataValidator.validate()'s own formula: max(interval*3, 900))
    cases = [
        ("1m",  "1min", 900),     # 60*3=180, floored to 900
        ("5m",  "5min", 900),     # 300*3=900, floor ties
        ("15m", "15min", 2700),   # 900*3=2700
        ("1h",  "1h",   10800),   # 3600*3=10800 -- must equal the OLD flat constant
        ("4h",  "4h",   43200),   # 14400*3=43200
        ("1d",  "1D",   259200),  # 86400*3=259200
    ]
    for tf, freq, expected_threshold in cases:
        fresh_df = _df_with_age(expected_threshold * 0.5, freq=freq)
        ok, msg = qe.DataValidator.validate(fresh_df, f"TEST:{tf}", timeframe=tf)
        check(f"{tf}: candle well within threshold ({expected_threshold}s) is accepted", ok)

        stale_df = _df_with_age(expected_threshold * 1.5, freq=freq)
        ok2, msg2 = qe.DataValidator.validate(stale_df, f"TEST:{tf}", timeframe=tf)
        check(f"{tf}: candle well beyond threshold ({expected_threshold}s) is rejected", not ok2)


def test_phase1_1h_behavior_unchanged_from_pre_patch_flat_constant():
    # The old code was a flat `if age > 10_800`. This proves the new
    # timeframe-aware formula produces the identical 10_800s (3h) cutoff
    # for the "1h" case specifically -- i.e. default/legacy behavior is
    # preserved bit-for-bit, not just "close enough".
    just_under = _df_with_age(10_800 - 60, freq="1h")
    ok, _ = qe.DataValidator.validate(just_under, "TEST:1h", timeframe="1h")
    check("1h: 10_740s old (just under old 3h cutoff) still accepted", ok)

    just_over = _df_with_age(10_800 + 60, freq="1h")
    ok2, _ = qe.DataValidator.validate(just_over, "TEST:1h", timeframe="1h")
    check("1h: 10_860s old (just over old 3h cutoff) still rejected", not ok2)


def test_phase1_default_timeframe_param_matches_prior_hardcoded_default():
    # validate() defaults timeframe="1h" when the caller doesn't pass one
    # (defensive default only -- the one real call site in fetch() always
    # passes it explicitly as of this patch). Confirms that default alone
    # doesn't silently change behavior for any caller that might still
    # omit it.
    df = _df_with_age(10_800 - 60, freq="1h")
    ok, _ = qe.DataValidator.validate(df, "TEST:no-tf-arg")
    check("validate() with no timeframe arg still uses the 1h/3h default", ok)


# ── RS-1.1 Phase 2: cache-fallback must not bypass freshness ────────
def test_phase2_stale_cache_is_rejected_not_served():
    fetcher = qe.DataFetcher({"exchange": "binance", "testnet": True,
                              "max_retries": 1, "retry_delay_sec": 0})
    # Populate the cache directly with data that is ALREADY stale for 5m
    # (threshold 900s) -- simulates time having passed since it was
    # legitimately cached fresh, without needing to sleep in the test.
    stale_df = _df_with_age(2000, freq="5min")   # 2000s > 900s threshold
    fetcher._cache["BTC/USDT:5m"] = stale_df

    fetcher._raw_fetch = lambda *a: (_ for _ in ()).throw(RuntimeError("network down"))
    result = fetcher.fetch("BTC/USDT", "5m", 50)
    check("stale cached data is NOT served as a fallback", result is None)


def test_phase2_fresh_cache_still_served_as_fallback():
    # Preserves the exact behavior test_task4 already covers: a cache
    # entry that is STILL genuinely fresh at fallback time must still be
    # served -- Phase 2 must not turn every cache-fallback into a reject.
    fetcher = qe.DataFetcher({"exchange": "binance", "testnet": True,
                              "max_retries": 1, "retry_delay_sec": 0})
    fresh_df = _df_with_age(120, freq="5min")   # 2 minutes old, well under 900s
    fetcher._cache["ETH/USDT:5m"] = fresh_df

    fetcher._raw_fetch = lambda *a: (_ for _ in ()).throw(RuntimeError("network down"))
    result = fetcher.fetch("ETH/USDT", "5m", 50)
    check("genuinely fresh cached data is still served as a fallback",
          result is not None)


def test_phase2_stale_cache_rejection_respects_timeframe():
    # Same age, different verdict depending on timeframe: 2h is stale for
    # "5m" (900s threshold) but fresh for "4h" (43200s threshold). Confirms
    # the cache-fallback re-validation genuinely uses per-timeframe context
    # rather than a single flat cutoff.
    fetcher = qe.DataFetcher({"exchange": "binance", "testnet": True,
                              "max_retries": 1, "retry_delay_sec": 0})
    two_hours_old_5m = _df_with_age(7200, freq="5min")
    fetcher._cache["BTC/USDT:5m"] = two_hours_old_5m
    fetcher._raw_fetch = lambda *a: (_ for _ in ()).throw(RuntimeError("down"))
    result_5m = fetcher.fetch("BTC/USDT", "5m", 50)
    check("2h-old cache rejected for 5m timeframe (900s threshold)", result_5m is None)

    two_hours_old_4h = _df_with_age(7200, freq="4h")
    fetcher._cache["BTC/USDT:4h"] = two_hours_old_4h
    result_4h = fetcher.fetch("BTC/USDT", "4h", 50)
    check("2h-old cache still served for 4h timeframe (43200s threshold)",
          result_4h is not None)


# ── RS-1.1 Phase 3: exchange init diagnostics ────────────────────────
def test_phase3_init_error_set_on_bad_exchange_name():
    fetcher = qe.DataFetcher({"exchange": "not_a_real_exchange_xyz", "testnet": True})
    check("_ex stays None on bad exchange name", fetcher._ex is None)
    check("_init_error is set", fetcher._init_error is not None)
    check("_init_error_type is 'config'", fetcher._init_error_type == "config")


def test_phase3_init_error_is_none_on_successful_init():
    fetcher = qe.DataFetcher({"exchange": "binance", "testnet": True})
    check("_ex is constructed on valid exchange name", fetcher._ex is not None)
    check("_init_error stays None on successful init", fetcher._init_error is None)
    check("_init_error_type stays None on successful init", fetcher._init_error_type is None)


def test_phase3_health_report_surfaces_init_error():
    fresh_state()
    scanner = ms.MultiSymbolScanner(watchlist=["BTC/USDT"],
                                    base_cfg={"asset": "BTC/USDT"}, timeframe="5m")
    w = list(scanner.workers.values())[0]

    class FakeFetcher:
        _init_error = "Unknown exchange id: 'not_real'"
    class FakeBot:
        fetcher = FakeFetcher()
    w.bot = FakeBot()

    report = scanner.health_report()
    check("exchange_init_errors key present in health_report()",
          "exchange_init_errors" in report)
    check("the injected init error is surfaced for the right symbol",
          report["exchange_init_errors"].get("BTC/USDT") == "Unknown exchange id: 'not_real'")


def test_phase3_health_report_empty_init_errors_on_healthy_workers():
    fresh_state()
    scanner = ms.MultiSymbolScanner(watchlist=["BTC/USDT", "ETH/USDT"],
                                    base_cfg={"asset": "BTC/USDT"}, timeframe="5m")
    # workers start with bot=None (not yet started) -- must not crash and
    # must not report a false error
    report = scanner.health_report()
    check("no false-positive init errors when workers haven't started yet",
          report["exchange_init_errors"] == {})


# ── RS-1.1 Phase 4: descriptive startup-failure reporting ───────────
def test_phase4_exception_class_is_exception_not_bare_base_exception():
    check("InsufficientTrainingDataError is an Exception subclass (caught "
          "by SymbolWorker.startup()'s existing except clause with no "
          "change needed there)",
          issubclass(qe.InsufficientTrainingDataError, Exception))
    exc = qe.InsufficientTrainingDataError(
        "Insufficient data for initial training: received 12 candles, required 250")
    check("the descriptive message survives str(exc) intact",
          str(exc) == "Insufficient data for initial training: received 12 candles, required 250")


def test_phase4_worker_startup_preserves_descriptive_message():
    fresh_state()
    w = make_worker(symbol="BTC/USDT", worker_max_retries=2,
                     worker_cooldown_base_sec=0.01, worker_cooldown_max_sec=1)
    _orig = ms._construct_bot_thread_safe
    ms._construct_bot_thread_safe = lambda cfg, **kwargs: (_ for _ in ()).throw(
        qe.InsufficientTrainingDataError(
            "Insufficient data for initial training: received 12 candles, required 250"))
    result = w.startup(None, None, None)
    ms._construct_bot_thread_safe = _orig

    check("startup() still returns False on this failure", result is False)
    check("worker enters recoverable cooldown, not lost (preserves RS-1 Task 1)",
          w.status == ms.SymbolWorker.STATUS_ERROR_COOLDOWN)
    check("worker.error holds the ACTUAL reason, not an opaque exit code",
          w.error == "Insufficient data for initial training: received 12 candles, required 250")
    check("worker.last_error_type correctly identifies the new exception type",
          w.last_error_type == "InsufficientTrainingDataError")


def test_phase4_bare_systemexit_still_caught_unchanged():
    # Regression guard: confirms the SystemExit half of RS-1 Task 1's
    # `except (Exception, SystemExit)` clause is untouched by this phase
    # -- any *other*, not-yet-known sys.exit() call is still caught
    # exactly as before.
    fresh_state()
    w = make_worker(symbol="ETH/USDT", worker_max_retries=2,
                     worker_cooldown_base_sec=0.01, worker_cooldown_max_sec=1)
    _orig = ms._construct_bot_thread_safe
    ms._construct_bot_thread_safe = lambda cfg, **kwargs: (_ for _ in ()).throw(SystemExit(1))
    result = w.startup(None, None, None)
    ms._construct_bot_thread_safe = _orig

    check("a bare SystemExit(1) is still caught, not left to kill the thread",
          result is False)
    check("worker still enters cooldown on a bare SystemExit",
          w.status == ms.SymbolWorker.STATUS_ERROR_COOLDOWN)


# ── RS-1.1 Phase 5: honest calibration reporting metric ──────────────
def _make_calibration_data(n=200, seed=7):
    import numpy as np
    rng = np.random.RandomState(seed)
    y_true = rng.binomial(1, 0.5, size=n).astype(float)
    # Correlated-but-noisy probabilities, matching the kind of raw model
    # output that actually needs isotonic calibration.
    y_prob = np.clip(y_true * 0.5 + rng.normal(0.4, 0.25, size=n), 0.01, 0.99)
    return y_true, y_prob


def test_phase5_brier_cal_unchanged_still_insample():
    # Proves self.brier_cal is BIT-FOR-BIT the same in-sample computation
    # as before this phase -- SystemHealthController and the CLI report
    # line both read this attribute directly and must see no change.
    import numpy as np
    from sklearn.isotonic import IsotonicRegression
    y_true, y_prob = _make_calibration_data()

    cal = qe.ProbabilityCalibrator()
    cal.fit(y_true, y_prob)

    # Independently recompute exactly what the ORIGINAL (pre-Phase-5) code
    # did: fit on all data, transform on the SAME data, score in-sample.
    ref = IsotonicRegression(out_of_bounds="clip")
    ref.fit(y_prob, y_true)
    ref_cal = ref.transform(y_prob)
    ref_brier_cal = float(np.mean((ref_cal - y_true) ** 2))

    check("brier_cal is still the exact original in-sample computation",
          abs(cal.brier_cal - ref_brier_cal) < 1e-9)


def test_phase5_brier_cal_oof_is_new_additive_field():
    y_true, y_prob = _make_calibration_data()
    cal = qe.ProbabilityCalibrator()
    result = cal.fit(y_true, y_prob)

    check("brier_cal_oof is populated on the instance after fit()",
          cal.brier_cal_oof is not None)
    check("brier_cal_oof is a plausible Brier score (0-1 range)",
          0.0 <= cal.brier_cal_oof <= 1.0)
    check("fit()'s return dict includes brier_cal_oof",
          "brier_cal_oof" in result)
    check("existing return dict keys are all still present (additive, not replaced)",
          {"brier_raw", "brier_cal", "improvement", "status"}.issubset(result.keys()))


def test_phase5_oof_and_insample_can_genuinely_differ():
    # The whole point of Phase 5: an honest out-of-fold score should NOT
    # generally equal the optimistic in-sample score. (They could
    # coincidentally match on trivial/degenerate data, so this checks
    # the realistic synthetic set above, not a mathematical guarantee.)
    y_true, y_prob = _make_calibration_data()
    cal = qe.ProbabilityCalibrator()
    cal.fit(y_true, y_prob)
    check("out-of-fold Brier differs from in-sample Brier on realistic data "
          "(in-sample was overstating calibration quality)",
          abs(cal.brier_cal_oof - cal.brier_cal) > 1e-6)


def test_phase5_deployed_calibrator_is_still_full_data_fit():
    # "Do not accidentally change the deployed calibrator's training
    # behavior" -- confirm self.calibrator (used by calibrate()/
    # calibrate_array() for real inference) is fit on ALL samples, not a
    # fold subset, by checking its learned range matches a fresh full-data
    # fit exactly.
    from sklearn.isotonic import IsotonicRegression
    import numpy as np
    y_true, y_prob = _make_calibration_data()
    cal = qe.ProbabilityCalibrator()
    cal.fit(y_true, y_prob)

    ref = IsotonicRegression(out_of_bounds="clip")
    ref.fit(y_prob, y_true)
    probe = np.array([0.1, 0.3, 0.5, 0.7, 0.9])
    check("deployed calibrator's predictions match a fresh full-data fit exactly",
          np.allclose(cal.calibrator.transform(probe), ref.transform(probe)))


def test_phase5_oof_helper_never_crashes_on_tiny_sample():
    import numpy as np
    y_true = np.array([1.0, 0.0, 1.0, 0.0, 1.0])
    y_prob = np.array([0.6, 0.4, 0.7, 0.3, 0.55])
    cal = qe.ProbabilityCalibrator()
    result = cal._out_of_fold_brier(y_true, y_prob)
    check("out-of-fold helper returns None (not a crash) on a too-small sample",
          result is None)


def test_phase5_health_controller_score_unaffected_by_new_field():
    # Direct proof that SystemHealthController's auto-pause-adjacent score
    # is untouched: same calibrator, same non-calibration inputs, only
    # difference is whether brier_cal_oof happens to be populated.
    fresh_state()
    y_true, y_prob = _make_calibration_data()
    cal = qe.ProbabilityCalibrator()
    cal.fit(y_true, y_prob)
    check("sanity: brier_cal_oof really is populated for this test", cal.brier_cal_oof is not None)

    hc = qe.SystemHealthController()
    result_with_oof = hc.compute(calibrator=cal, drift_engine=None, recent_trades=[])

    cal.brier_cal_oof = None   # simulate the pre-Phase-5 state (field absent/None)
    result_without_oof = hc.compute(calibrator=cal, drift_engine=None, recent_trades=[])

    check("calibration_score is identical with or without brier_cal_oof present",
          result_with_oof["calibration_score"] == result_without_oof["calibration_score"])
    check("composite health_score is identical with or without brier_cal_oof present",
          result_with_oof["health_score"] == result_without_oof["health_score"])


# ── RS-1.1 Phase 6: timeframe-map unification ────────────────────────
SUPPORTED_TFS = ["1m", "5m", "15m", "30m", "1h", "4h", "1d"]
UNSUPPORTED_TFS = ["3m", "2h", "6h", "8h", "12h"]


def test_phase6a_canonical_mapping_consistency():
    # quantex_engine.TIMEFRAME_SECONDS and multi_symbol.TIMEFRAME_SECONDS
    # must now be the SAME object (alias), not just equal-by-coincidence.
    check("multi_symbol.TIMEFRAME_SECONDS IS quantex_engine.TIMEFRAME_SECONDS "
          "(true alias, not a second hand-maintained copy)",
          ms.TIMEFRAME_SECONDS is qe.TIMEFRAME_SECONDS)
    check("keys match exactly", set(ms.TIMEFRAME_SECONDS.keys()) == set(qe.TIMEFRAME_SECONDS.keys()))
    for tf in SUPPORTED_TFS:
        check(f"{tf}: multi_symbol and quantex_engine values match",
              ms.TIMEFRAME_SECONDS.get(tf) == qe.TIMEFRAME_SECONDS.get(tf))


def test_phase6a_canonical_values_unchanged():
    expected = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800,
                "1h": 3600, "4h": 14400, "1d": 86400}
    for tf, sec in expected.items():
        check(f"{tf} -> {sec}s (unchanged from before Phase 6)",
              qe.TIMEFRAME_SECONDS.get(tf) == sec)


def test_phase6b_tf_minutes_conversion():
    for tf in SUPPORTED_TFS:
        minutes = qe.DataIntegrityEngine.TF_MINUTES.get(tf)
        seconds = qe.TIMEFRAME_SECONDS.get(tf)
        check(f"{tf}: TF_MINUTES * 60 == TIMEFRAME_SECONDS ({minutes}*60=={seconds})",
              minutes * 60 == seconds)


def test_phase6c_next_candle_secs_1d_no_longer_falls_back_to_60min():
    fresh_state()
    cfg = dict(qe.CONFIG)
    cfg["timeframe"] = "1d"
    bot = qe.QuantexUltimate(cfg)
    # _next_candle_secs() only needs self.cfg["timeframe"] and the clock --
    # no need to run full startup() to exercise this specific method.
    secs = bot._next_candle_secs()
    # A correct 1440-minute cycle can never leave more than 86400s (24h)
    # until the next boundary; the old 60-minute-fallback bug could only
    # ever return a value under 3600s (1h). This distinguishes them
    # regardless of what moment "now" happens to be during the test run.
    check("1d candle timing is computed on a ~24h cycle, not a 1h fallback "
          f"(got {secs:.0f}s, must exceed 3600s)",
          secs > 3600)
    check("1d candle timing never exceeds a full day + buffer",
          secs <= 86400 + 60)


def test_phase6c_next_candle_secs_supported_timeframes_unchanged():
    # Existing behavior check for the non-1d timeframes this method
    # already handled correctly before Phase 6.
    fresh_state()
    for tf in ["1m", "5m", "15m", "30m", "1h", "4h"]:
        cfg = dict(qe.CONFIG)
        cfg["timeframe"] = tf
        bot = qe.QuantexUltimate(cfg)
        secs = bot._next_candle_secs()
        max_expected = qe.TIMEFRAME_SECONDS[tf] + 60  # + small buffer margin
        check(f"{tf}: next-candle timing stays within its own cycle length",
              secs <= max_expected)


def test_phase6d_unsupported_timeframes_not_accidentally_added():
    for tf in UNSUPPORTED_TFS:
        check(f"{tf}: still NOT in quantex_engine.TIMEFRAME_SECONDS",
              tf not in qe.TIMEFRAME_SECONDS)
        check(f"{tf}: still NOT in multi_symbol.TIMEFRAME_SECONDS",
              tf not in ms.TIMEFRAME_SECONDS)
        check(f"{tf}: still NOT in DataIntegrityEngine.TF_MINUTES",
              tf not in qe.DataIntegrityEngine.TF_MINUTES)
    check("exactly 7 supported timeframes, not more",
          len(qe.TIMEFRAME_SECONDS) == 7)


def test_phase6e_candle_gate_still_accepts_all_seven_supported():
    gate = ms._CandleGate()
    import pandas as pd
    for tf in SUPPORTED_TFS:
        idx = pd.date_range(end=pd.Timestamp.utcnow(), periods=5, freq="1min", tz="UTC")
        df = pd.DataFrame({"open":1.0,"high":1.0,"low":1.0,"close":1.0,"volume":1.0}, index=idx)
        _, dropped, detail = gate.enforce(df, tf)
        check(f"_CandleGate still recognizes '{tf}' as a known timeframe "
              f"(not the 'unknown timeframe' defensive-drop path)",
              "unknown timeframe" not in detail)


def test_phase6e_datavalidator_still_accepts_all_seven_supported():
    for tf in SUPPORTED_TFS:
        df = _df_with_age(60, freq="1min")  # very fresh, should pass regardless of tf threshold
        ok, msg = qe.DataValidator.validate(df, f"TEST:{tf}", timeframe=tf)
        check(f"DataValidator still validates '{tf}' without error", ok)


# ── RS-1.1 Phase 7: dashboard DOM contract repair ────────────────────
def _read_project_file(relpath):
    with open(os.path.join(_PROJECT_ROOT, relpath), "r", encoding="utf-8") as f:
        return f.read()


def test_phase7_full_selector_cross_reference():
    import re
    js = _read_project_file(os.path.join("static", "script.js"))
    html = _read_project_file(os.path.join("templates", "index.html"))

    js_ids = set(re.findall(r"getElementById\(['\"]([\w-]+)['\"]\)", js))
    js_query = set(re.findall(r"querySelector\(['\"]#([\w-]+)", js))
    html_ids = set(re.findall(r'id="([\w-]+)"', html))

    all_js_targets = js_ids | js_query
    missing = sorted(all_js_targets - html_ids)
    check(f"every JS-referenced DOM id/selector exists in index.html "
          f"({len(all_js_targets)} targets checked, missing={missing})",
          missing == [])


def test_phase7_three_previously_missing_tables_now_present():
    import re
    html = _read_project_file(os.path.join("templates", "index.html"))
    for table_id in ["tradesTable", "signalsTable", "pfOpenTable"]:
        pattern = rf'<table\s+id="{table_id}"'
        check(f"#{table_id} is now a real <table> element (was entirely absent before Phase 7)",
              re.search(pattern, html) is not None)


def test_phase7_table_column_counts_match_renderer_colspan():
    # The empty-state <td colspan="N"> must match the number of <th> the
    # same table declares -- a mismatch would look fine empty but misalign
    # once real rows render.
    import re
    html = _read_project_file(os.path.join("templates", "index.html"))
    expected_cols = {"tradesTable": 10, "signalsTable": 8, "pfOpenTable": 5}
    for table_id, n_cols in expected_cols.items():
        m = re.search(rf'<table\s+id="{table_id}".*?</table>', html, re.DOTALL)
        check(f"#{table_id} block found for column-count check", m is not None)
        block = m.group(0)
        th_count = len(re.findall(r"<th>", block))
        colspan_match = re.search(r'colspan="(\d+)"', block)
        check(f"#{table_id}: <th> count ({th_count}) matches expected ({n_cols})",
              th_count == n_cols)
        check(f"#{table_id}: empty-state colspan matches <th> count",
              colspan_match is not None and int(colspan_match.group(1)) == th_count)


def test_phase7_dashboard_renders_with_all_tables_via_flask_client():
    # End-to-end: not just "the source text contains the id somewhere",
    # but "Flask actually renders a page containing it" -- catches a
    # Jinja templating error that a plain text search wouldn't.
    import importlib
    import app as app_module
    importlib.reload(app_module)
    client = app_module.app.test_client()
    resp = client.get("/")
    check("GET / still returns 200 after the dashboard DOM fix",
          resp.status_code == 200)
    body = resp.data.decode("utf-8")
    for table_id in ["tradesTable", "signalsTable", "pfOpenTable"]:
        check(f"rendered page body actually contains #{table_id}",
              f'id="{table_id}"' in body)


def test_phase7_html_structurally_valid():
    # Catches an unclosed/mismatched tag introduced by the edit -- cheap
    # sanity check, not a full HTML5-conformance validator.
    import html.parser
    class _Checker(html.parser.HTMLParser):
        def __init__(self):
            super().__init__()
            self.stack = []
            self.errors = []
        def handle_starttag(self, tag, attrs):
            if tag not in {"br", "img", "input", "meta", "link", "hr"}:
                self.stack.append(tag)
        def handle_endtag(self, tag):
            if not self.stack or self.stack[-1] != tag:
                self.errors.append(f"mismatch at </{tag}>")
            else:
                self.stack.pop()
    html_src = _read_project_file(os.path.join("templates", "index.html"))
    c = _Checker()
    c.feed(html_src)
    check("index.html has no unclosed/mismatched tags after the Phase 7 edit",
          c.stack == [] and c.errors == [])


def test_phase7_no_unrelated_backend_file_touched():
    # Phase 7 was scoped to templates/index.html only (script.js needed no
    # change once inspected) -- confirms app.py's route set is unchanged.
    routes_now = set()
    import re
    app_src = _read_project_file("app.py")
    for m in re.finditer(r'@app\.route\("([^"]+)"', app_src):
        routes_now.add(m.group(1))
    # RC2 (audit F-06) deliberately added exactly two URL paths for the shared
    # paper-execution halt (/api/halt [GET, POST] and /api/halt/release): the
    # original 25 paths + those 2. Anything else added or removed still fails.
    rc2_halt_paths = {"/api/halt", "/api/halt/release"}
    check("app.py has exactly the original 25 route paths plus the two RC2 halt paths "
          "(nothing else added/removed)",
          rc2_halt_paths <= routes_now and len(routes_now - rc2_halt_paths) == 25)


# ── RS-1.1 Phase 8: DataFetcher.fetch() exception classification ────
def _fresh_fetcher(**cfg_overrides):
    cfg = dict(qe.CONFIG)
    cfg.update({"exchange": "binance", "testnet": True,
                "max_retries": 3, "retry_delay_sec": 0})
    cfg.update(cfg_overrides)
    return qe.DataFetcher(cfg)


def test_phase8_classification_authentication_error():
    f = _fresh_fetcher()
    f._raw_fetch = lambda *a: (_ for _ in ()).throw(ccxt.AuthenticationError("bad key"))
    result = f.fetch("BTC/USDT", "5m", 50)
    check("AuthenticationError classified as 'auth'", f._last_fetch_error_type == "auth")
    check("no cache present -> returns None", result is None)


def test_phase8_classification_bad_symbol():
    f = _fresh_fetcher()
    f._raw_fetch = lambda *a: (_ for _ in ()).throw(ccxt.BadSymbol("no such market"))
    f.fetch("NOT/AREAL", "5m", 50)
    check("BadSymbol classified as 'config'", f._last_fetch_error_type == "config")


def test_phase8_classification_network_error():
    f = _fresh_fetcher()
    f._raw_fetch = lambda *a: (_ for _ in ()).throw(ccxt.NetworkError("timed out"))
    f.fetch("BTC/USDT", "5m", 50)
    check("NetworkError classified as 'network'", f._last_fetch_error_type == "network")


def test_phase8_classification_network_error_subclass():
    # NetworkError is caught as a subtree -- a concrete subclass must also
    # classify as "network", not fall through to a more generic bucket.
    f = _fresh_fetcher()
    f._raw_fetch = lambda *a: (_ for _ in ()).throw(ccxt.RequestTimeout("timeout"))
    f.fetch("BTC/USDT", "5m", 50)
    check("RequestTimeout (a NetworkError subclass) still classified as 'network'",
          f._last_fetch_error_type == "network")


def test_phase8_classification_generic_exchange_error():
    f = _fresh_fetcher()
    f._raw_fetch = lambda *a: (_ for _ in ()).throw(ccxt.ExchangeError("exchange-side issue"))
    f.fetch("BTC/USDT", "5m", 50)
    check("generic ExchangeError classified as 'exchange_error'",
          f._last_fetch_error_type == "exchange_error")


def test_phase8_classification_unknown_for_ordinary_exception():
    f = _fresh_fetcher()
    f._raw_fetch = lambda *a: (_ for _ in ()).throw(ValueError("not a ccxt error at all"))
    f.fetch("BTC/USDT", "5m", 50)
    check("an ordinary Python exception classifies as 'unknown'",
          f._last_fetch_error_type == "unknown")
    check("the actual message is still preserved for the operator",
          f._last_fetch_error == "not a ccxt error at all")


def test_phase8_ccxt_unavailable_does_not_crash_classification():
    # The edge case caught during implementation: if CCXT_OK is False, the
    # name `ccxt` is never bound at module level -- classification must
    # degrade to "unknown" rather than raise a fresh NameError inside the
    # except block (which would crash fetch() entirely).
    f = _fresh_fetcher()
    f._raw_fetch = lambda *a: (_ for _ in ()).throw(RuntimeError("ccxt unavailable"))
    _orig_ccxt_ok = qe.CCXT_OK
    qe.CCXT_OK = False
    try:
        result = f.fetch("BTC/USDT", "5m", 50)   # must not raise
        check("fetch() does not raise when CCXT_OK is False during classification",
              True)
        check("classification safely degrades to 'unknown' when CCXT_OK is False",
              f._last_fetch_error_type == "unknown")
    finally:
        qe.CCXT_OK = _orig_ccxt_ok


def test_phase8_retry_count_unchanged_across_all_classifications():
    for exc_type, exc_instance in [
        (ccxt.AuthenticationError, ccxt.AuthenticationError("x")),
        (ccxt.BadSymbol, ccxt.BadSymbol("x")),
        (ccxt.NetworkError, ccxt.NetworkError("x")),
        (ccxt.ExchangeError, ccxt.ExchangeError("x")),
        (ValueError, ValueError("x")),
    ]:
        f = _fresh_fetcher(max_retries=3)
        call_count = {"n": 0}
        def raiser(*a, _exc=exc_instance):
            call_count["n"] += 1
            raise _exc
        f._raw_fetch = raiser
        f.fetch("BTC/USDT", "5m", 50)
        check(f"{exc_type.__name__}: exactly max_retries=3 attempts made "
              f"(got {call_count['n']}) -- retry count unaffected by classification",
              call_count["n"] == 3)


def test_phase8_retry_delay_unchanged():
    import time as _time
    f = _fresh_fetcher(max_retries=2, retry_delay_sec=0.05)
    f._raw_fetch = lambda *a: (_ for _ in ()).throw(ccxt.NetworkError("x"))
    t0 = _time.time()
    f.fetch("BTC/USDT", "5m", 50)
    elapsed = _time.time() - t0
    # 2 attempts -> 2 sleeps of 0.05s each (loop sleeps after every failed
    # attempt, including the last) -- classification must not skip or add
    # a sleep.
    check(f"retry_delay_sec is still honored per-attempt (elapsed={elapsed:.3f}s, expected >=0.09s)",
          elapsed >= 0.09)


def test_phase8_final_return_value_unchanged_no_cache():
    f = _fresh_fetcher()
    f._raw_fetch = lambda *a: (_ for _ in ()).throw(ccxt.AuthenticationError("x"))
    result = f.fetch("BTC/USDT", "5m", 50)
    check("with no cache present, fetch() still returns None regardless of error type",
          result is None)


def test_phase8_cache_fallback_behavior_unchanged():
    # Populate cache with fresh data via a successful call, then force
    # every subsequent attempt to fail with each classified error type in
    # turn -- cache-fallback (Phase 2 logic) must still trigger identically.
    for exc_instance in [ccxt.AuthenticationError("x"), ccxt.BadSymbol("x"),
                         ccxt.NetworkError("x"), ccxt.ExchangeError("x"), ValueError("x")]:
        f = _fresh_fetcher()
        fresh_df = _df_with_age(60, freq="5min")
        f._cache["BTC/USDT:5m"] = fresh_df
        f._raw_fetch = lambda *a, _exc=exc_instance: (_ for _ in ()).throw(_exc)
        result = f.fetch("BTC/USDT", "5m", 50)
        check(f"cache fallback still returns fresh cached data when {type(exc_instance).__name__} occurs",
              result is not None)


def test_phase8_no_new_exception_propagation():
    for exc_instance in [ccxt.AuthenticationError("x"), ccxt.BadSymbol("x"),
                         ccxt.NetworkError("x"), ccxt.ExchangeError("x"), ValueError("x")]:
        f = _fresh_fetcher()
        f._raw_fetch = lambda *a, _exc=exc_instance: (_ for _ in ()).throw(_exc)
        try:
            f.fetch("BTC/USDT", "5m", 50)
            check(f"fetch() swallows {type(exc_instance).__name__} exactly as before "
                  f"(no new propagation)", True)
        except Exception as leaked:
            check(f"fetch() swallows {type(exc_instance).__name__} exactly as before "
                  f"(no new propagation) -- LEAKED: {leaked}", False)


def test_phase8_health_report_exchange_init_errors_unchanged():
    fresh_state()
    scanner = ms.MultiSymbolScanner(watchlist=["BTC/USDT"],
                                    base_cfg={"asset": "BTC/USDT"}, timeframe="5m")
    w = list(scanner.workers.values())[0]

    class FakeFetcher:
        _init_error = "Unknown exchange id: 'not_real'"
        _init_error_type = "config"
        _last_fetch_error = None
        _last_fetch_error_type = None
    class FakeBot:
        fetcher = FakeFetcher()
    w.bot = FakeBot()

    report = scanner.health_report()
    check("exchange_init_errors still populated exactly as in Phase 3",
          report["exchange_init_errors"].get("BTC/USDT") == "Unknown exchange id: 'not_real'")


def test_phase8_health_report_exchange_fetch_errors_appears_separately():
    fresh_state()
    scanner = ms.MultiSymbolScanner(watchlist=["BTC/USDT"],
                                    base_cfg={"asset": "BTC/USDT"}, timeframe="5m")
    w = list(scanner.workers.values())[0]

    class FakeFetcher:
        _init_error = None
        _init_error_type = None
        _last_fetch_error = "connection reset"
        _last_fetch_error_type = "network"
    class FakeBot:
        fetcher = FakeFetcher()
    w.bot = FakeBot()

    report = scanner.health_report()
    check("exchange_fetch_errors key present", "exchange_fetch_errors" in report)
    check("exchange_init_errors stays empty when only a fetch error exists (independent keys)",
          report["exchange_init_errors"] == {})
    entry = report["exchange_fetch_errors"].get("BTC/USDT")
    check("exchange_fetch_errors carries the message", entry is not None and entry["error"] == "connection reset")
    check("exchange_fetch_errors carries the classified type", entry is not None and entry["type"] == "network")


def test_phase8_health_report_both_error_types_coexist_independently():
    fresh_state()
    scanner = ms.MultiSymbolScanner(watchlist=["BTC/USDT"],
                                    base_cfg={"asset": "BTC/USDT"}, timeframe="5m")
    w = list(scanner.workers.values())[0]

    class FakeFetcher:
        _init_error = "Unknown exchange id: 'x'"
        _init_error_type = "config"
        _last_fetch_error = "rate limited"
        _last_fetch_error_type = "network"
    class FakeBot:
        fetcher = FakeFetcher()
    w.bot = FakeBot()

    report = scanner.health_report()
    check("init error and fetch error both surfaced simultaneously, independently",
          report["exchange_init_errors"].get("BTC/USDT") == "Unknown exchange id: 'x'"
          and report["exchange_fetch_errors"].get("BTC/USDT", {}).get("type") == "network")


def test_phase8_fetch_diagnostics_do_not_alter_unrelated_health_fields():
    fresh_state()
    scanner = ms.MultiSymbolScanner(watchlist=["BTC/USDT", "ETH/USDT"],
                                    base_cfg={"asset": "BTC/USDT"}, timeframe="5m")
    report_before = scanner.health_report()

    w = list(scanner.workers.values())[0]
    class FakeFetcher:
        _init_error = None
        _init_error_type = None
        _last_fetch_error = "some transient issue"
        _last_fetch_error_type = "network"
    class FakeBot:
        fetcher = FakeFetcher()
    w.bot = FakeBot()
    report_after = scanner.health_report()

    for key in ["worker_count", "workers_by_status", "active_workers",
               "cooldown_workers", "permanent_failures", "exchange_connectivity_suspect"]:
        check(f"'{key}' unaffected by a populated exchange_fetch_errors entry",
              report_before[key] == report_after[key])


# ── Post-Paper-Ready-Validated hotfix: duplicate-entry guard ────────
def test_hotfix_execute_refuses_second_entry_while_position_open():
    import logging, pandas as pd, numpy as np
    logging.disable(logging.INFO)
    cfg = dict(qe.CONFIG)
    cfg["dry_run"] = True
    cfg["testnet"] = True
    cfg["asset"] = "BTC/USDT"
    bot = qe.QuantexUltimate(cfg)

    n = 400
    idx = pd.date_range(end=pd.Timestamp.utcnow().floor("1h") - pd.Timedelta(hours=1),
                        periods=n, freq="1h", tz="UTC")
    close_prices = 60000 + np.cumsum(np.random.RandomState(42).randn(n) * 20)
    synthetic_df = pd.DataFrame({
        "open": close_prices, "high": close_prices + 15, "low": close_prices - 15,
        "close": close_prices, "volume": abs(np.random.randn(n)) * 100,
    }, index=idx)
    bot._get_data = lambda *a, **kw: synthetic_df.copy()
    bot.startup()
    logging.disable(logging.NOTSET)

    # RC2: _execute() now refuses to simulate a fill without a volatility input
    # (audit F-03/F-04). The production feature frame always carries atr_pct
    # (= ATR14/close); this raw-OHLCV fixture must too.
    bot._last_df = synthetic_df.assign(atr_pct=(synthetic_df["high"] - synthetic_df["low"]) / synthetic_df["close"])
    entry_price = float(synthetic_df["close"].iloc[-1])
    risk = qe.RiskReport(trade_allowed=True, risk_score=20.0, position_size_usd=100.0,
                         position_size_units=0.01, entry_price=entry_price,
                         stop_price=entry_price - 200, target_price=entry_price + 400,
                         risk_reward_ratio=2.0)
    expert = {"final_signal": "BUY", "confidence": 65.0, "ensemble_prob": 0.6,
              "direction": 1, "risk_multiplier": 1.0, "exec_size_factor": 1.0,
              "regime": "trend_up"}

    bot._execute(expert, risk)
    first_id = bot._active_signal_id
    first_active_trade = dict(bot._active_trade) if bot._active_trade else None
    check("first _execute() call opens a position", first_id is not None)

    # Position is still open (no SL/TP hit) -- call _execute() again with
    # another valid signal, exactly as a second candle's pipeline might.
    bot._execute(expert, risk)

    check("second _execute() call while position is open is a no-op "
          "(_active_signal_id unchanged, not overwritten)",
          bot._active_signal_id == first_id)
    check("_active_trade dict itself is unchanged by the refused second call",
          bot._active_trade == first_active_trade)

    trades = bot.trade_db.get_trades(limit=20, closed_only=False)
    open_trades = [t for t in trades if t["id"] == first_id and not t["time_close"]]
    orphaned = [t for t in trades if t["id"] != first_id and t.get("symbol") == "BTC/USDT"
               and not t["time_close"]]
    check("exactly one open trade exists for this symbol, not two",
          len(open_trades) == 1 and len(orphaned) == 0)


def test_hotfix_execute_still_opens_normally_when_no_position_is_open():
    # The guard must not block a legitimate first entry -- confirms this
    # is additive, not a behavior change for the normal case.
    fresh_state()   # isolate per-symbol state: a position persisted by an earlier
                    # test in this shared CWD would (correctly) be restored on startup
    import logging, pandas as pd, numpy as np
    logging.disable(logging.INFO)
    cfg = dict(qe.CONFIG)
    cfg["dry_run"] = True
    cfg["testnet"] = True
    cfg["asset"] = "ETH/USDT"
    bot = qe.QuantexUltimate(cfg)
    n = 400
    idx = pd.date_range(end=pd.Timestamp.utcnow().floor("1h") - pd.Timedelta(hours=1),
                        periods=n, freq="1h", tz="UTC")
    close_prices = 3000 + np.cumsum(np.random.RandomState(43).randn(n) * 5)
    synthetic_df = pd.DataFrame({
        "open": close_prices, "high": close_prices + 3, "low": close_prices - 3,
        "close": close_prices, "volume": abs(np.random.randn(n)) * 50,
    }, index=idx)
    bot._get_data = lambda *a, **kw: synthetic_df.copy()
    bot.startup()
    logging.disable(logging.NOTSET)

    check("_active_trade starts None before any entry", bot._active_trade is None)
    # RC2: _execute() now refuses to simulate a fill without a volatility input
    # (audit F-03/F-04). The production feature frame always carries atr_pct
    # (= ATR14/close); this raw-OHLCV fixture must too.
    bot._last_df = synthetic_df.assign(atr_pct=(synthetic_df["high"] - synthetic_df["low"]) / synthetic_df["close"])
    entry_price = float(synthetic_df["close"].iloc[-1])
    risk = qe.RiskReport(trade_allowed=True, risk_score=20.0, position_size_usd=100.0,
                         position_size_units=0.01, entry_price=entry_price,
                         stop_price=entry_price - 20, target_price=entry_price + 40,
                         risk_reward_ratio=2.0)
    expert = {"final_signal": "BUY", "confidence": 65.0, "ensemble_prob": 0.6,
              "direction": 1, "risk_multiplier": 1.0, "exec_size_factor": 1.0,
              "regime": "trend_up"}
    bot._execute(expert, risk)
    check("a legitimate first entry still opens a position normally "
          "(guard does not block the no-existing-position case)",
          bot._active_trade is not None)


def test_hotfix_execute_permits_legitimate_reentry_after_proper_close():
    # Closes a gap in the two tests above: neither proved the guard lets
    # a SECOND, legitimate trade open after the FIRST one properly closes
    # via SL/TP -- only that it blocks while still open, and that a fresh
    # bot's first-ever entry works. This is the sequential-trades case.
    fresh_state()   # isolate per-symbol state: a position persisted by an earlier
                    # test in this shared CWD would (correctly) be restored on startup
    import logging, pandas as pd, numpy as np
    logging.disable(logging.INFO)
    cfg = dict(qe.CONFIG)
    cfg["dry_run"] = True
    cfg["testnet"] = True
    cfg["asset"] = "BTC/USDT"
    bot = qe.QuantexUltimate(cfg)
    n = 400
    idx = pd.date_range(end=pd.Timestamp.utcnow().floor("1h") - pd.Timedelta(hours=1),
                        periods=n, freq="1h", tz="UTC")
    close_prices = 60000 + np.cumsum(np.random.RandomState(99).randn(n) * 20)
    synthetic_df = pd.DataFrame({
        "open": close_prices, "high": close_prices + 15, "low": close_prices - 15,
        "close": close_prices, "volume": abs(np.random.randn(n)) * 100,
    }, index=idx)
    bot._get_data = lambda *a, **kw: synthetic_df.copy()
    bot.startup()
    logging.disable(logging.NOTSET)

    # RC2: _execute() now refuses to simulate a fill without a volatility input
    # (audit F-03/F-04). The production feature frame always carries atr_pct
    # (= ATR14/close); this raw-OHLCV fixture must too.
    bot._last_df = synthetic_df.assign(atr_pct=(synthetic_df["high"] - synthetic_df["low"]) / synthetic_df["close"])
    entry_price = float(synthetic_df["close"].iloc[-1])
    risk = qe.RiskReport(trade_allowed=True, risk_score=20.0, position_size_usd=100.0,
                         position_size_units=0.01, entry_price=entry_price,
                         stop_price=entry_price - 200, target_price=entry_price + 400,
                         risk_reward_ratio=2.0)
    expert = {"final_signal": "BUY", "confidence": 65.0, "ensemble_prob": 0.6,
              "direction": 1, "risk_multiplier": 1.0, "exec_size_factor": 1.0,
              "regime": "trend_up"}
    bot._execute(expert, risk)
    first_id = bot._active_signal_id

    # The exit must come from a candle AFTER the entry candle: the entry
    # candle's own high/low happened before the entry fill and can never
    # trigger the position's stop/target (paper-accounting fix).
    exit_candle = synthetic_df.copy()
    exit_candle.loc[synthetic_df.index[-1] + pd.Timedelta(hours=1)] = [
        entry_price, risk.target_price + 50, risk.target_price - 50,
        risk.target_price, 100.0]
    # RC2: keep the production invariant that the working frame carries atr_pct
    exit_candle = exit_candle.assign(atr_pct=(exit_candle["high"] - exit_candle["low"]) / exit_candle["close"])
    bot._last_df = exit_candle
    bot._check_active_trade(exit_candle)
    check("first trade closes properly before the re-entry attempt",
          bot._active_trade is None)

    risk2 = qe.RiskReport(trade_allowed=True, risk_score=20.0, position_size_usd=100.0,
                          position_size_units=0.01, entry_price=entry_price + 500,
                          stop_price=entry_price + 300, target_price=entry_price + 900,
                          risk_reward_ratio=2.0)
    bot._execute(expert, risk2)
    check("a legitimate second entry after a proper close is NOT blocked "
          "by the guard (this is the sequential-trades case, distinct "
          "from the still-open duplicate case)",
          bot._active_trade is not None and bot._active_signal_id != first_id)


# ── Task 5: dashboard reconciliation ────────────────────────────────
def test_task5_reconciliation_catches_impossible_state():
    fresh_state()
    scanner = ms.MultiSymbolScanner(watchlist=["BTC/USDT"],
                                    base_cfg={"asset": "BTC/USDT"}, timeframe="5m")
    scanner._scanner_status = "starting_workers"
    scanner._thread = threading.Thread(target=lambda: None)
    scanner._thread.start()
    scanner._thread.join()
    reconciled = scanner._reconcile_status()
    check("stale 'starting_workers' + dead thread reconciles to 'crashed'",
          reconciled == "crashed")
    check("status_summary() serves the reconciled value, never the raw stale one",
          scanner.status_summary()["scanner_status"] == "crashed")


def test_task5_no_false_positive_on_healthy_running_state():
    fresh_state()
    scanner = ms.MultiSymbolScanner(watchlist=["BTC/USDT"],
                                    base_cfg={"asset": "BTC/USDT"}, timeframe="5m")
    scanner._scanner_status = "running"
    scanner._thread = threading.Thread(target=lambda: time.sleep(1))
    scanner._thread.start()
    check("a genuinely alive thread's status is left untouched",
          scanner._reconcile_status() == "running")
    scanner._stop_flag.set()
    scanner._thread.join(timeout=2)


# ── Task 6: runtime health report ───────────────────────────────────
def test_task6_health_report_aggregates_correctly():
    fresh_state()
    scanner = ms.MultiSymbolScanner(
        watchlist=["BTC/USDT", "ETH/USDT", "SOL/USDT", "XRP/USDT"],
        base_cfg={"asset": "BTC/USDT"}, timeframe="5m")
    w = list(scanner.workers.values())
    w[0].status = ms.SymbolWorker.STATUS_WAITING
    w[1].status = ms.SymbolWorker.STATUS_READY
    try:
        raise RuntimeError("simulated")
    except Exception as exc:
        w[2]._enter_cooldown(exc, phase="evaluate")

    report = scanner.health_report()
    check("worker_count correct", report["worker_count"] == 4)
    check("active_workers correct", report["active_workers"] == 2)
    check("cooldown_workers correct", report["cooldown_workers"] == 1)
    check("exchange_connectivity_suspect False at 1/4 (below threshold)",
          report["exchange_connectivity_suspect"] is False)
    check("resource snapshot present or honestly absent, never wrong",
          "resource_snapshot_available" in report)


# ── End-to-end: real thread lifecycle ───────────────────────────────
def test_full_lifecycle_survives_and_stops_cleanly():
    fresh_state()
    scanner = ms.MultiSymbolScanner(
        watchlist=["BTC/USDT", "ETH/USDT"],
        base_cfg={"asset": "BTC/USDT", "worker_max_retries": 2,
                  "worker_cooldown_base_sec": 0.05, "worker_cooldown_max_sec": 1},
        timeframe="5m")

    _orig_construct = ms._construct_bot_thread_safe
    call_n = {"n": 0}

    def flaky(cfg, **kwargs):
        call_n["n"] += 1
        if cfg.get("asset") == "ETH/USDT" and call_n["n"] <= 2:
            raise SystemExit(1)

        class FakeBot:
            def startup(self): pass
            trade_db = journal = port_guardian = watchdog = None
            def shutdown(self): pass
        return FakeBot()
    ms._construct_bot_thread_safe = flaky

    _orig_evaluate = ms.SymbolWorker.evaluate

    def stub_evaluate(self):
        if self.bot is None:
            return None
        self.cycles_completed += 1
        self.status = self.STATUS_WAITING
        return None
    ms.SymbolWorker.evaluate = stub_evaluate

    scanner.start()
    time.sleep(0.3)
    check("scanner reaches genuinely running state", scanner._reconcile_status() == "running")
    check("healthy symbol unaffected by the other symbol's failure",
          scanner.workers["BTC/USDT"].status == ms.SymbolWorker.STATUS_WAITING)

    stopped = scanner.stop()
    check("clean stop() returns True (fully finished)", stopped is True)
    check("clean stop reaches 'stopped', not misidentified as 'crashed'",
          scanner._reconcile_status() == "stopped")

    ms._construct_bot_thread_safe = _orig_construct
    ms.SymbolWorker.evaluate = _orig_evaluate


if __name__ == "__main__":
    test_task1_systemexit_does_not_kill_batch()
    test_task2_backoff_progression_and_permanent_failure()
    test_task2_successful_recovery_resets_state()
    test_task2_scanner_integration_retry_and_filter()
    test_task4_diagnostics_distinguish_stale_from_cache_fallback()
    test_phase1_timeframe_aware_stale_threshold()
    test_phase1_1h_behavior_unchanged_from_pre_patch_flat_constant()
    test_phase1_default_timeframe_param_matches_prior_hardcoded_default()
    test_phase2_stale_cache_is_rejected_not_served()
    test_phase2_fresh_cache_still_served_as_fallback()
    test_phase2_stale_cache_rejection_respects_timeframe()
    test_phase3_init_error_set_on_bad_exchange_name()
    test_phase3_init_error_is_none_on_successful_init()
    test_phase3_health_report_surfaces_init_error()
    test_phase3_health_report_empty_init_errors_on_healthy_workers()
    test_phase4_exception_class_is_exception_not_bare_base_exception()
    test_phase4_worker_startup_preserves_descriptive_message()
    test_phase4_bare_systemexit_still_caught_unchanged()
    test_phase5_brier_cal_unchanged_still_insample()
    test_phase5_brier_cal_oof_is_new_additive_field()
    test_phase5_oof_and_insample_can_genuinely_differ()
    test_phase5_deployed_calibrator_is_still_full_data_fit()
    test_phase5_oof_helper_never_crashes_on_tiny_sample()
    test_phase5_health_controller_score_unaffected_by_new_field()
    test_phase6a_canonical_mapping_consistency()
    test_phase6a_canonical_values_unchanged()
    test_phase6b_tf_minutes_conversion()
    test_phase6c_next_candle_secs_1d_no_longer_falls_back_to_60min()
    test_phase6c_next_candle_secs_supported_timeframes_unchanged()
    test_phase6d_unsupported_timeframes_not_accidentally_added()
    test_phase6e_candle_gate_still_accepts_all_seven_supported()
    test_phase6e_datavalidator_still_accepts_all_seven_supported()
    test_phase7_full_selector_cross_reference()
    test_phase7_three_previously_missing_tables_now_present()
    test_phase7_table_column_counts_match_renderer_colspan()
    test_phase7_dashboard_renders_with_all_tables_via_flask_client()
    test_phase7_html_structurally_valid()
    test_phase7_no_unrelated_backend_file_touched()
    test_phase8_classification_authentication_error()
    test_phase8_classification_bad_symbol()
    test_phase8_classification_network_error()
    test_phase8_classification_network_error_subclass()
    test_phase8_classification_generic_exchange_error()
    test_phase8_classification_unknown_for_ordinary_exception()
    test_phase8_ccxt_unavailable_does_not_crash_classification()
    test_phase8_retry_count_unchanged_across_all_classifications()
    test_phase8_retry_delay_unchanged()
    test_phase8_final_return_value_unchanged_no_cache()
    test_phase8_cache_fallback_behavior_unchanged()
    test_phase8_no_new_exception_propagation()
    test_phase8_health_report_exchange_init_errors_unchanged()
    test_phase8_health_report_exchange_fetch_errors_appears_separately()
    test_phase8_health_report_both_error_types_coexist_independently()
    test_phase8_fetch_diagnostics_do_not_alter_unrelated_health_fields()
    test_hotfix_execute_refuses_second_entry_while_position_open()
    test_hotfix_execute_still_opens_normally_when_no_position_is_open()
    test_hotfix_execute_permits_legitimate_reentry_after_proper_close()
    test_task5_reconciliation_catches_impossible_state()
    test_task5_no_false_positive_on_healthy_running_state()
    test_task6_health_report_aggregates_correctly()
    test_full_lifecycle_survives_and_stops_cleanly()
    fresh_state()

    print(f"\n{'='*60}")
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} check(s):")
        for f in FAILURES:
            print(f"  - {f}")
        sys.exit(1)
    else:
        print("ALL TESTS PASSED")
        sys.exit(0)
