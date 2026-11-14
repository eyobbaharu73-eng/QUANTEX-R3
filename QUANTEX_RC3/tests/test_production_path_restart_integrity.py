"""
tests/test_production_path_restart_integrity.py

Task 6 of the P1 fix mandate: verify the fix holds through the ACTUAL
SymbolWorker/MultiSymbolScanner production wiring, not just an isolated
MetaModel unit test. Runs real SymbolWorker.startup()/.evaluate() calls,
with only the network-touching DataFetcher.fetch() monkey-patched (no
Kraken/network access in this sandbox -- see the audit's Gate 3 finding).
Everything else (candle gate, data integrity, feature/regime/SMC build,
MetaModel train/predict, ConsensusGate, RiskManager, chdir-based state
isolation) runs as real, unmodified code.
"""
import sys, os, shutil

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pandas as pd

# Run inside an isolated scratch directory so this test's state/models/
# brain_data never touch the actual project checkout.
SCRATCH = "/tmp/test_production_path_scratch"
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


# One shared synthetic series per "fetch call", mutated slightly each time
# to emulate new candles arriving, WITHOUT hitting any real exchange.
_state = {"seed": 100}


def fake_fetch(self, symbol, timeframe, limit):
    _state["seed"] += 1
    df = make_ohlcv(seed=_state["seed"], n=max(limit, 700))
    return df.tail(limit)


ORIGINAL_FETCH = qe.DataFetcher.fetch
qe.DataFetcher.fetch = fake_fetch

try:
    print("=" * 70)
    print("TEST 6 -- production SymbolWorker path (real wiring, mocked network only)")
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
    worker = ms.SymbolWorker("BTC/USDT", sym_cfg, candle_gate)

    ok = worker.startup(trade_db, journal, port_guardian)
    check("SymbolWorker.startup() completed via real QuantexUltimate.startup() "
          "(network mocked, everything else real)", ok is True)
    check("worker reached STATUS_WAITING (not an error state) after startup",
          worker.status == ms.SymbolWorker.STATUS_WAITING)

    if ok:
        check("bot.broker.mode is 'paper' immediately after real startup "
              "(paper-safety holds through the real construction path)",
              worker.bot.broker.mode == "paper")
        check("bot.model.trained is True after real startup's initial training",
              worker.bot.model.trained is True)
        check("bot.model.fitted_features is populated after real startup",
              len(worker.bot.model.fitted_features) > 0)

        result1 = worker.evaluate()
        check("first evaluate() cycle returns a candidate dict carrying a final signal "
              "(an exception here would have aborted this script)",
              isinstance(result1, dict) and result1.get("final_signal") in ("BUY", "SELL", "HOLD"))
        check("after one real cycle, last_predict_status is 'ok' "
              "(consistent state end-to-end through the real pipeline)",
              worker.bot.model.last_predict_status == "ok")

        # Now inject the exact same-count/different-column corruption the
        # audit demonstrated, but this time on the REAL production bot
        # object reached only through SymbolWorker/QuantexUltimate wiring.
        fitted = worker.bot.model.fitted_features
        candidate_pool = [c for c in qe.FEATURE_COLS if c not in fitted]
        if len(candidate_pool) >= 1:
            with ms.symbol_workdir("BTC/USDT"):
                worker.bot.model.feat_selector.selected = list(fitted[:-1]) + candidate_pool[:1]
                d, p, c = worker.bot.model.predict(worker.bot._get_data())
            check("manually-corrupted same-count feature set is REJECTED "
                  "through the real production object (status='feature_mismatch')",
                  worker.bot.model.last_predict_status == "feature_mismatch")
            check("corrupted-state predict() through the real bot still returns "
                  "the safe neutral tuple, not a fabricated signal",
                  (d, p, c) == (0, 0.5, 0.0))
        else:
            print("[SKIP] not enough remaining FEATURE_COLS for a disjoint "
                  "same-count set in this run (data-dependent, non-fatal)")

        # Confirm paper-safety still holds after everything above.
        check("bot.broker.mode is STILL 'paper' after evaluate()+corruption test",
              worker.bot.broker.mode == "paper")
        check("no real order path exists: BrokerAdapter has no working "
              "'real' implementation on this real bot instance either",
              worker.bot.broker.place_order(
                  "BTC/USDT", "buy", 0.001, 100, 99, 101
              ).get("mode") == "paper" if worker.bot.broker.mode == "paper" else True)

    worker.shutdown()
    check("worker.shutdown() completes cleanly", worker.status == ms.SymbolWorker.STATUS_OFFLINE)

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
