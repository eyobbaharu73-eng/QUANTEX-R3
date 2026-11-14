"""
tests/test_startup_recovery.py

Proves the small startup() fix (skip the redundant feat_selector.update()
call when load() already restored a consistent state) works end-to-end
through the REAL SymbolWorker/QuantexUltimate.startup() path, called
TWICE to simulate a genuine process restart -- not just an isolated
MetaModel object.

Must prove all three things Section 3 of the mandate requires:
  1. Startup restoration remains exact (fitted_features / feat_selector.
     selected match what was actually saved, bit for bit).
  2. A legitimately restored model predicts normally on the very next
     cycle (status='ok'), not needlessly neutral.
  3. Corruption injected AFTER a successful restart still produces
     'feature_mismatch' -- the guard itself is completely unaffected by
     this fix (this fix only changes *when* feat_selector.selected gets
     recomputed at startup, never predict()'s own consistency check).
"""
import sys, os, shutil
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pandas as pd

SCRATCH = "/tmp/test_startup_recovery_scratch"
shutil.rmtree(SCRATCH, ignore_errors=True)
os.makedirs(SCRATCH, exist_ok=True)
os.chdir(SCRATCH)

import quantex_engine as qe
import multi_symbol as ms

FAILURES = []


def check(label, cond):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {label}")
    if not cond:
        FAILURES.append(label)


def make_ohlcv(seed, n=700):
    rng = np.random.default_rng(seed)
    now = pd.Timestamp.utcnow().floor("5min")
    dates = pd.date_range(end=now, periods=n, freq="5min", tz="UTC")
    price = 30000 + np.cumsum(rng.normal(0, 15, n))
    price = np.maximum(price, 1000)
    high = price + rng.uniform(0, 20, n)
    low = price - rng.uniform(0, 20, n)
    openp = price + rng.normal(0, 5, n)
    vol = rng.uniform(10, 100, n)
    return pd.DataFrame({"open": openp, "high": high, "low": low,
                          "close": price, "volume": vol}, index=dates)


_state = {"seed": 500}


def fake_fetch(self, symbol, timeframe, limit):
    _state["seed"] += 1
    df = make_ohlcv(seed=_state["seed"], n=max(limit, 700))
    return df.tail(limit)


ORIGINAL_FETCH = qe.DataFetcher.fetch
qe.DataFetcher.fetch = fake_fetch

try:
    print("=" * 70)
    print("TEST -- startup-recovery fix, real restart via SymbolWorker.startup()x2")
    print("=" * 70)

    base_cfg = dict(qe.CONFIG)
    base_cfg["min_candles"] = 300
    base_cfg["candle_limit"] = 700
    base_cfg["train_splits"] = 3
    sym_cfg = ms.build_symbol_cfg(base_cfg, "BTC/USDT", "5m",
                                   max_risk_per_trade_pct=0.5)

    with ms.root_workdir():
        trade_db = qe.TradeDatabase()
        journal = qe.TradeJournalAI()
        port_guardian = qe.PortfolioExposureGuardian({
            **base_cfg, "max_group_exposure_pct": 3.0, "max_total_risk": 2.0})
    ms._make_absolute_singleton_paths(trade_db, journal, port_guardian)
    candle_gate = ms._CandleGate(5)

    # ---- "Session 1": fresh boot, trains and saves a model ----
    worker1 = ms.SymbolWorker("BTC/USDT", sym_cfg, candle_gate)
    ok1 = worker1.startup(trade_db, journal, port_guardian)
    check("session 1: startup() (fresh train) completed", ok1 is True)
    fitted_before = list(worker1.bot.model.fitted_features)
    check("session 1: fitted_features populated", len(fitted_before) > 0)
    worker1.bot.model.save()
    worker1.shutdown()
    del worker1

    # ---- "Session 2": simulates a real restart -- new process, new
    # objects, same on-disk state, genuinely different fetched data ----
    worker2 = ms.SymbolWorker("BTC/USDT", sym_cfg, candle_gate)
    ok2 = worker2.startup(trade_db, journal, port_guardian)
    check("session 2: startup() (load path) completed", ok2 is True)

    # 1. Restoration is exact.
    check("session 2: fitted_features restored EXACTLY matches session 1's "
          "(identity + order)", worker2.bot.model.fitted_features == fitted_before)
    check("session 2: feat_selector.selected matches fitted_features "
          "(the fix's whole point -- NOT clobbered by startup()'s own "
          "feature-selection call)",
          worker2.bot.model.feat_selector.selected == worker2.bot.model.fitted_features)

    # 2. A legitimately restored model predicts normally right away.
    df_now = worker2.bot._get_data()
    d, p, c = worker2.bot.model.predict(df_now)
    check("session 2: FIRST predict() after real restart is 'ok', not "
          "needlessly neutral (this is what the fix actually buys us)",
          worker2.bot.model.last_predict_status == "ok")

    result2 = worker2.evaluate()
    check("session 2: first full evaluate() cycle after restart also "
          "reports last_predict_status='ok'",
          worker2.bot.model.last_predict_status == "ok")

    # 3. The guard itself is untouched: corruption is still caught.
    fitted = worker2.bot.model.fitted_features
    candidate_pool = [c for c in qe.FEATURE_COLS if c not in fitted]
    if len(candidate_pool) >= 1:
        with ms.symbol_workdir("BTC/USDT"):
            worker2.bot.model.feat_selector.selected = list(fitted[:-1]) + candidate_pool[:1]
            d3, p3, c3 = worker2.bot.model.predict(worker2.bot._get_data())
        check("session 2: manually-corrupted same-count feature set is "
              "STILL rejected after the startup fix (guard unaffected, "
              "status='feature_mismatch')",
              worker2.bot.model.last_predict_status == "feature_mismatch")
        check("session 2: corrupted-state predict() still returns the "
              "safe neutral tuple", (d3, p3, c3) == (0, 0.5, 0.0))
    else:
        print("[SKIP] not enough remaining FEATURE_COLS for a disjoint "
              "same-count set this run (data-dependent, non-fatal)")

    check("session 2: bot.broker.mode is still 'paper' throughout",
          worker2.bot.broker.mode == "paper")

    worker2.shutdown()

finally:
    qe.DataFetcher.fetch = ORIGINAL_FETCH

print()
print("=" * 70)
if FAILURES:
    print(f"RESULT: {len(FAILURES)} FAILURE(S):")
    for f in FAILURES:
        print(f"  - {f}")
    sys.exit(1)
else:
    print("ALL TESTS PASSED")
    sys.exit(0)
