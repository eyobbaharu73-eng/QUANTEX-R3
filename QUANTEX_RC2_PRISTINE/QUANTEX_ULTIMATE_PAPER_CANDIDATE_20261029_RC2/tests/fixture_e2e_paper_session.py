"""
fixture_e2e_paper_session.py  --  EVIDENCE CLASS A (FIXTURE), NOT market evidence.
======================================================================
Runs the REAL SymbolWorker / QuantexUltimate pipeline (real feature engine,
real model training, real regime/consensus/risk gates, real ExecutionSimulator,
real BrokerAdapter, real TradeDatabase + state persistence) on a SYNTHETIC
random-walk OHLCV feed (network mocked). Nothing here is real market data and
nothing here says anything about profitability.

Steps (each reported, none forced):
  1. startup + initial training            (real code, synthetic data)
  2. one strategy evaluation cycle         -> the strategy's own decision (BUY/SELL/HOLD + reasons)
  3. FIXTURE ONLY: inject a qualified BUY candidate through the real
     execute_candidate() so the fill/accounting/persistence path is exercised.
     This trade is NOT strategy-generated and is labelled as such.
  4. shutdown, then restart a fresh worker and confirm the open paper position is restored.

Usage: python tests/fixture_e2e_paper_session.py   (prints a JSON summary last)
"""
import json, os, shutil, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np, pandas as pd
SCRATCH = tempfile.mkdtemp(prefix="qtx_e2e_fixture_")
os.chdir(SCRATCH)
import quantex_engine as qe, multi_symbol as ms

def make_ohlcv(seed, n=700):
    rng = np.random.default_rng(seed)
    now = pd.Timestamp.utcnow().floor("5min")
    dates = pd.date_range(end=now, periods=n, freq="5min", tz="UTC")
    price = np.maximum(30000 + np.cumsum(rng.normal(0, 15, n)), 1000)
    return pd.DataFrame({"open": price + rng.normal(0, 5, n), "high": price + rng.uniform(0, 20, n),
                         "low": price - rng.uniform(0, 20, n), "close": price, "volume": rng.uniform(10, 100, n)}, index=dates)

qe.DataFetcher.fetch = lambda self, s, tf, limit: make_ohlcv(7, max(limit, 700)).tail(limit)
S = {"evidence_class": "A (fixture, synthetic data, real code)", "market_data": "SYNTHETIC random walk (network mocked)"}
base = dict(qe.CONFIG); base.update({"min_candles": 300, "candle_limit": 700, "train_splits": 3})
cfg = ms.build_symbol_cfg(base, "BTC/USDT", "5m", max_risk_per_trade_pct=0.5)
with ms.root_workdir():
    db = qe.TradeDatabase(); jr = qe.TradeJournalAI()
    pg = qe.PortfolioExposureGuardian({**base, "max_group_exposure_pct": 3.0, "max_total_risk": 2.0})
ms._make_absolute_singleton_paths(db, jr, pg)
gate = ms._CandleGate(5)
w = ms.SymbolWorker("BTC/USDT", cfg, gate)
S["startup_ok"] = bool(w.startup(db, jr, pg))
S["broker_mode"] = w.bot.broker.mode; S["dry_run"] = w.bot.cfg.get("dry_run")
S["model_trained"] = bool(w.bot.model.trained); S["fitted_features"] = len(w.bot.model.fitted_features)
S["feature_frame_atr_pct_last"] = (float(w.bot._last_df["atr_pct"].iloc[-1]) if w.bot._last_df is not None and "atr_pct" in w.bot._last_df else None)
cand = w.evaluate()
exp = (cand or {}).get("expert", {})
S["strategy_decision"] = {"final_signal": (cand or {}).get("final_signal"), "confidence": exp.get("confidence"),
                           "grade": exp.get("grade"), "regime": exp.get("regime"),
                           "block_reasons": exp.get("block_reasons") or exp.get("reasons") or exp.get("rejection_reason")}
S["strategy_generated_fill"] = bool(w.bot._active_trade)
S["candle_gate"] = gate.stats()
# ---- FIXTURE-ONLY injected entry through the real worker/bot/simulator/broker path
fx = {"note": "FIXTURE: injected BUY candidate; NOT strategy-generated"}
if cand and w.bot._active_trade is None:
    inj = dict(cand); ex = dict(cand["expert"]); ex["final_signal"] = "BUY"; ex["direction"] = 1
    ex["confidence"] = 85.0          # FIXTURE: clears the min_confidence gate so the fill path is reached
    ex["risk_multiplier"] = 1.0; ex["exec_size_factor"] = 1.0   # FIXTURE: a HOLD candidate carries multiplier 0
    inj["expert"] = ex
    res = w.execute_candidate(inj, adjusted_risk_pct=0.5)
    fx["result"] = {k: (v if not isinstance(v, dict) else "<dict>") for k, v in res.items()}
    t = w.bot._active_trade
    if t:
        fee_rate = w.bot._fee_rate()
        fx["position"] = {"entry": t["entry"], "stop": t["stop"], "target": t["target"], "size_units": t["size_units"],
                          "entry_fee": t["entry_fee"], "fee_rate": fee_rate,
                          "entry_fee_matches_notional_x_rate": abs(t["entry_fee"] - t["entry"] * t["size_units"] * fee_rate) < 1e-9}
        last_close = float(w.bot._last_df["close"].iloc[-1]); atr = float(w.bot._last_df["atr_pct"].iloc[-1])
        fx["signal_price"] = last_close; fx["atr_fraction"] = atr
        fx["entry_vs_last_close_pct"] = round((t["entry"] / last_close - 1) * 100, 4)
        fx["expected_slippage_pct_at_jitter_1"] = round(0.03 + atr * 0.15 * 100, 4)   # normal mode: base + atr*mult*100
        fx["position_notional_usd"] = round(t["entry"] * t["size_units"], 2)
    else:
        fx["rejection"] = getattr(w.bot, "last_execution_rejection", None)
S["fixture_fill"] = fx
S["open_trades_in_db"] = len([x for x in db.get_trades(limit=50) if not x.get("closed")]) if hasattr(db, "get_trades") else None
w.shutdown()
# ---- restart: a fresh worker must restore the open paper position
w2 = ms.SymbolWorker("BTC/USDT", cfg, ms._CandleGate(5))
S["restart_startup_ok"] = bool(w2.startup(db, jr, pg))
t2 = w2.bot._active_trade if w2.bot else None
S["restart_restored_position"] = bool(t2) and bool(fx.get("position")) and abs(t2["entry"] - fx["position"]["entry"]) < 1e-9
w2.shutdown()
print("E2E_FIXTURE_SUMMARY " + json.dumps(S, default=str))
