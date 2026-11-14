"""
test_rc2_execution_simulation.py
======================================================================
RC2 regression tests for the independent-audit findings

  F-02  entry-delay price movement was reported but never used for the fill
        (and the refetch call could never succeed: fetch() was called with
        no arguments)
  F-03  a simulator exception fell back to an ideal, zero-cost fill
  F-04  the simulator received atr_ratio*0.01 (a unitless ratio) where it
        documents ATR as a fraction of price

Evidence class: A (unit / fixture tests). Real objects (ExecutionSimulator,
BrokerAdapter, the real QuantexUltimate._execute) are used; only the data
source and the bookkeeping collaborators are test doubles that COUNT their
calls so "no position / balance / journal change" is asserted, not assumed.

Usage: python tests/test_rc2_execution_simulation.py   (exit 0 = all pass)
"""
import json
import math
import os
import sys
import tempfile
import threading
import time
import types
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

_THIS = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_THIS)
sys.path.insert(0, _ROOT)
_SCRATCH = tempfile.mkdtemp(prefix="qtx_rc2sim_")
os.chdir(_SCRATCH)

import quantex_engine as qe  # noqa: E402
import multi_symbol as ms  # noqa: E402

FAILURES = []


def check(name, ok):
    print(f"[{'PASS' if ok else 'FAIL'}] {name}")
    if not ok:
        FAILURES.append(name)


def close(a, b, rel=1e-9):
    return math.isclose(a, b, rel_tol=rel, abs_tol=1e-9)


def raises(exc_type, fn, *a, **k):
    try:
        fn(*a, **k)
    except exc_type:
        return True
    except Exception as e:  # wrong type
        print("   unexpected exception:", type(e).__name__, e)
        return False
    return False


# ══ A. units: ATR fraction, formula, dimensional consistency (F-04) ═══════
print("=" * 70); print("A -- slippage model units (F-04)"); print("=" * 70)
sim = qe.ExecutionSimulator("normal")
# normal: base 0.03 %, atr mult 0.15  ->  slip% = 0.03 + atr_fraction*0.15*100
r = sim.simulate_fill(50000.0, 1, atr_pct=0.002, jitter=1.0)
check("normal mode, price 50 000, ATR 0.2% of price: slippage = 0.03 + 0.002*0.15*100 = 0.06 %",
      close(r["slippage_pct"], 0.06))
check("BUY fill = 50 000 * (1 + 0.06/100) = 50 030.0 (costs applied once)", close(r["fill_price"], 50030.0))
r = sim.simulate_fill(50000.0, -1, atr_pct=0.002, jitter=1.0)
check("SELL fill = 50 000 * (1 - 0.06/100) = 49 970.0 (slippage works against a seller)", close(r["fill_price"], 49970.0))
r_lo = sim.simulate_fill(100.0, 1, atr_pct=0.002, jitter=1.0)
r_hi = sim.simulate_fill(50000.0, 1, atr_pct=0.002, jitter=1.0)
check("same ATR fraction at different price levels -> same slippage % (dimensionless)",
      close(r_lo["slippage_pct"], r_hi["slippage_pct"]))
check("...and the absolute fill offset scales with price (0.06 at 100, 30.0 at 50 000)",
      close(r_lo["fill_price"] - 100.0, 0.06) and close(r_hi["fill_price"] - 50000.0, 30.0))
slips = [sim.simulate_fill(1000.0, 1, atr_pct=a, jitter=1.0)["slippage_pct"] for a in (0.0, 0.001, 0.005, 0.02, 0.05)]
check("higher volatility never lowers cost (monotonic non-decreasing)", all(x <= y for x, y in zip(slips, slips[1:])))
check("zero volatility leaves exactly the base cost (0.03 %)", close(slips[0], 0.03))
for mode, base, mult in (("optimistic", 0.01, 0.05), ("normal", 0.03, 0.15), ("stress", 0.08, 0.35)):
    q = qe.ExecutionSimulator(mode).simulate_fill(2000.0, 1, atr_pct=0.01, jitter=1.0)
    check(f"{mode}: slippage = {base} + 0.01*{mult}*100 = {base + 0.01*mult*100:.4f} %", close(q["slippage_pct"], base + 0.01 * mult * 100))
check("result separates base and volatility components that add up to the total",
      close(r["base_slippage_pct"] + r["volatility_slippage_pct"], r["slippage_pct"], rel=1e-3))
for bad in (-0.1, 1.5, float("nan"), float("inf"), None, "x", 3.0):
    check(f"atr_pct={bad!r} (not a 0..1 fraction) is refused, e.g. the unitless atr_ratio",
          raises(qe.ExecutionSimulationError, sim.simulate_fill, 100.0, 1, atr_pct=bad, jitter=1.0))
for bad in (0, -5, float("nan"), None, "abc"):
    check(f"intended_price={bad!r} refused", raises(qe.ExecutionSimulationError, sim.simulate_fill, bad, 1, 0.002, jitter=1.0))
for bad in (0, 2, None, "buy"):
    check(f"direction={bad!r} refused (previously returned an ideal zero-cost fill for 0)",
          raises(qe.ExecutionSimulationError, sim.simulate_fill, 100.0, bad, 0.002, jitter=1.0))
check("jitter<=0 refused", raises(qe.ExecutionSimulationError, sim.simulate_fill, 100.0, 1, 0.002, jitter=0))
js = {sim.simulate_fill(100.0, 1, 0.002)["jitter"] for _ in range(30)}
check("default jitter still randomizes within 0.7..1.3 (documented behaviour preserved)", len(js) > 1 and all(0.7 <= j <= 1.3 for j in js))

# ══ B. entry delay uses the observed price (F-02) ════════════════════════
print("=" * 70); print("B -- entry-delay fill model (F-02)"); print("=" * 70)
imm = sim.simulate_fill(100.0, 1, 0.002, jitter=1.0)
up = sim.simulate_fill(100.0, 1, 0.002, future_price=101.0, delayed=True, jitter=1.0)
dn = sim.simulate_fill(100.0, 1, 0.002, future_price=99.0, delayed=True, jitter=1.0)
check("BUY: price rose during the delay -> the fill is WORSE than the immediate fill",
      up["fill_price"] > imm["fill_price"] and close(up["fill_price"], 101.0 * 1.0006))
check("BUY: price fell during the delay -> the fill is BETTER than the immediate fill, costs still applied",
      dn["fill_price"] < imm["fill_price"] and close(dn["fill_price"], 99.0 * 1.0006))
s_up = sim.simulate_fill(100.0, -1, 0.002, future_price=101.0, delayed=True, jitter=1.0)
s_dn = sim.simulate_fill(100.0, -1, 0.002, future_price=99.0, delayed=True, jitter=1.0)
check("SELL: price rose -> better fill; price fell -> worse fill (adverse slippage on the observed price)",
      close(s_up["fill_price"], 101.0 * 0.9994) and close(s_dn["fill_price"], 99.0 * 0.9994))
check("delayed result reports basis=observed price and the measured movement",
      up["fill_basis"] == "observed_after_delay" and close(up["basis_price"], 101.0)
      and close(up["price_change_pct_during_delay"], 1.0))
check("slippage % is identical with and without delay (same cost model, different basis)",
      close(up["slippage_pct"], imm["slippage_pct"]))
check("zero delay unchanged: basis is the signal price and no movement is reported",
      imm["fill_basis"] == "signal_price" and close(imm["fill_price"], 100.0 * 1.0006)
      and imm["price_change_during_delay"] is None)
check("delay requested but NO observation -> refused (signal price NOT silently substituted)",
      raises(qe.ExecutionSimulationError, sim.simulate_fill, 100.0, 1, 0.002, None, True, 1.0))
for bad in (float("nan"), 0, -1.0, "x", float("inf")):
    check(f"observation {bad!r} refused", raises(qe.ExecutionSimulationError, sim.simulate_fill,
                                                  100.0, 1, 0.002, bad, True, 1.0))
check("observation +25% away from the signal price is treated as bad data, not market movement",
      raises(qe.ExecutionSimulationError, sim.simulate_fill, 100.0, 1, 0.002, 125.0, True, 1.0))


# ══ test doubles for the real _execute path ═════════════════════════════
class Counter:
    """Counts every call; used for every bookkeeping collaborator."""
    def __init__(self, ret=None):
        self.calls = []
        self.ret = ret

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)

        def f(*a, **k):
            self.calls.append((name, a, k))
            return self.ret
        return f


class FakeMeta(Counter):
    def record_signal(self, *a, **k):
        self.calls.append(("record_signal", a, k))
        return "SIG-1"


class FakeFetcher:
    """Real DataFetcher.fetch() signature; counts misuse. Observation is scripted."""
    def __init__(self, price=None, ts=None, exc=None, bad=None):
        self.price, self.ts, self.exc, self.bad = price, ts, exc, bad
        self.fetch_calls = 0
        self.obs_calls = 0

    def fetch(self, symbol, timeframe, limit):          # exactly the real signature
        self.fetch_calls += 1
        raise AssertionError("fetch() must not be used for the post-delay observation")

    def fetch_latest_observation(self, symbol, timeframe):
        self.obs_calls += 1
        if self.exc:
            raise self.exc
        if self.bad is not None:
            return self.bad
        return {"price": self.price, "candle_ts": self.ts}


SIG_TS = pd.Timestamp(datetime.now(timezone.utc).replace(second=0, microsecond=0) - timedelta(minutes=5))


def make_bot(cfg_over=None, atr_pct=0.002, atr_ratio=3.0, mode="normal", fetcher=None):
    b = qe.QuantexUltimate.__new__(qe.QuantexUltimate)
    b.cfg = {**qe.CONFIG, "asset": "BTC/USDT", "timeframe": "5m", "simulate_entry_delay": False,
             "bt_commission": 0.001, **(cfg_over or {})}
    b._active_trade = None
    b._active_signal_id = None
    b._last_alert = None
    b.bayes_sizer = None
    b.session_analyzer = None
    b.model = None
    b.model_registry = None
    b.alerts = None
    b.exec_sim = qe.ExecutionSimulator(mode)
    b.broker = qe.BrokerAdapter("paper")
    b.executor = Counter()
    b.fetcher = fetcher
    idx = pd.DatetimeIndex([SIG_TS - pd.Timedelta(minutes=5 * k) for k in (3, 2, 1, 0)])
    b._last_df = pd.DataFrame({"close": [50000.0] * 4, "atr_pct": [atr_pct] * 4,
                               "atr_ratio": [atr_ratio] * 4}, index=idx)
    b.meta_labeler = FakeMeta()
    b.port_guardian = Counter()
    b.risk = Counter()
    b.journal = Counter()
    b.trade_db = Counter()
    b._persisted = Counter()
    b._persist_active_trade = lambda: b._persisted.calls.append("persist")
    return b


def make_risk(entry=50000.0, stop=49500.0, target=51500.0, units=0.01):
    return types.SimpleNamespace(trade_allowed=True, entry_price=entry, stop_price=stop, target_price=target,
                                 position_size_units=units, risk_reward_ratio=3.0, risk_score=0.1)


EXPERT = {"final_signal": "BUY", "risk_multiplier": 1.0, "exec_size_factor": 1.0, "confidence": 70.0,
          "direction": 1, "ensemble_prob": 0.6, "regime": "trend"}
_real_uniform = np.random.uniform


def fix_jitter(v=1.0):
    np.random.uniform = lambda a, b, *x, **k: v


def free_jitter():
    np.random.uniform = _real_uniform


def side_effects(b):
    return {"fills": len(b.broker._fills), "active": b._active_trade, "meta": len(b.meta_labeler.calls),
            "pg": len(b.port_guardian.calls), "risk": len(b.risk.calls), "journal": len(b.journal.calls),
            "db": len(b.trade_db.calls), "persist": len(b._persisted.calls)}


NO_CHANGE = {"fills": 0, "active": None, "meta": 0, "pg": 0, "risk": 0, "journal": 0, "db": 0, "persist": 0}

# ══ C. real _execute: zero delay, units, fee/slippage accounting ═════════════
print("=" * 70); print("C -- _execute: zero delay, ATR units end-to-end, fee/slippage"); print("=" * 70)
fix_jitter(1.0)
b = make_bot(atr_pct=0.002, atr_ratio=3.0)       # atr_ratio deliberately != 1: it must NOT be what drives cost
b._execute(EXPERT, make_risk())
t = b._active_trade
check("_execute filled and opened a position", t is not None and b.last_execution_rejection is None)
exp_fill = 50000.0 * (1 + 0.06 / 100)
check("fill price uses ATR/close = 0.002 (0.06 % slippage), not atr_ratio*0.01 (old: 0.18 %)", close(t["entry"], exp_fill))
check("slippage is embedded in the entry price exactly once (broker echo == position entry)",
      close(b.broker._fills[-1]["entry"], t["entry"]))
check("entry fee = fill notional x bt_commission, charged separately (not inside the price)",
      close(t["entry_fee"], exp_fill * 0.01 * 0.001))
rec = [c for c in b.trade_db.calls if c[0] == "record_trade_open"][0][2]
check("trade journal records the same fill price, the 0.06 % slippage and the fee (no double counting)",
      close(rec["entry_price"], exp_fill) and close(rec["slippage_pct"], 0.06) and close(rec["entry_fee"], t["entry_fee"]))
b0 = make_bot(atr_pct=0.0, atr_ratio=3.0); b0._execute(EXPERT, make_risk())
b2 = make_bot(atr_pct=0.01, atr_ratio=1.0); b2._execute(EXPERT, make_risk())
check("more volatility (ATR 1% vs 0%) -> a worse BUY fill", b2._active_trade["entry"] > b0._active_trade["entry"])
check("zero ATR leaves only the base cost 0.03 %", close(b0._active_trade["entry"], 50000.0 * 1.0003))
sell = make_bot(); sell._execute({**EXPERT, "final_signal": "SELL", "direction": -1},
                                 make_risk(entry=50000.0, stop=50500.0, target=48500.0))
check("SELL entry fills below the signal price", sell._active_trade["entry"] < 50000.0)
dup = make_bot(); dup._execute(EXPERT, make_risk()); n = len(dup.broker._fills)
dup._execute(EXPERT, make_risk())
check("duplicate protection: a second entry while a position is open is refused (no second fill)",
      len(dup.broker._fills) == n == 1)

# ══ D. real _execute: entry delay ═══════════════════════════════════════════
print("=" * 70); print("D -- _execute with simulate_entry_delay"); print("=" * 70)
fix_jitter(1.0)
f_up = FakeFetcher(price=50400.0, ts=SIG_TS + pd.Timedelta(minutes=5))
d = make_bot({"simulate_entry_delay": True}, mode="optimistic", fetcher=f_up)
t0 = time.time(); d._execute(EXPERT, make_risk()); took = time.time() - t0
exp = 50400.0 * (1 + (0.01 + 0.002 * 0.05 * 100) / 100)
check("delayed entry fills from the OBSERVED price 50 400 (+costs), not the signal price",
      d._active_trade is not None and close(d._active_trade["entry"], exp))
check("the simulated latency was actually waited (0.1 s) and one observation was taken",
      took >= 0.09 and f_up.obs_calls == 1 and f_up.fetch_calls == 0)
i = make_bot({"simulate_entry_delay": False}, mode="optimistic"); i._execute(EXPERT, make_risk())
check("immediate and delayed execution give DIFFERENT fills when the market moved",
      not close(i._active_trade["entry"], d._active_trade["entry"]) and d._active_trade["entry"] > i._active_trade["entry"])
f_dn = FakeFetcher(price=49800.0, ts=SIG_TS + pd.Timedelta(minutes=5))
dd = make_bot({"simulate_entry_delay": True}, mode="optimistic", fetcher=f_dn); dd._execute(EXPERT, make_risk())
check("price fell during the delay -> better BUY fill than immediate", dd._active_trade["entry"] < i._active_trade["entry"])


def rejected(bot, stage=None, contains=None):
    r = bot.last_execution_rejection
    ok = r is not None and side_effects(bot) == NO_CHANGE
    if stage: ok = ok and r["stage"] == stage
    if contains: ok = ok and contains in r["error"]
    return ok


cases = {
    "no data source": make_bot({"simulate_entry_delay": True}, mode="optimistic", fetcher=None),
    "data source without observation support": make_bot({"simulate_entry_delay": True}, mode="optimistic", fetcher=types.SimpleNamespace()),
    "observation request raises": make_bot({"simulate_entry_delay": True}, mode="optimistic", fetcher=FakeFetcher(exc=ConnectionError("net down"))),
    "observation price NaN": make_bot({"simulate_entry_delay": True}, mode="optimistic", fetcher=FakeFetcher(price=float("nan"), ts=SIG_TS)),
    "observation price zero": make_bot({"simulate_entry_delay": True}, mode="optimistic", fetcher=FakeFetcher(price=0.0, ts=SIG_TS)),
    "observation malformed": make_bot({"simulate_entry_delay": True}, mode="optimistic", fetcher=FakeFetcher(bad={"nope": 1})),
    "stale observation (older than the signal candle)": make_bot({"simulate_entry_delay": True}, mode="optimistic",
                                                                  fetcher=FakeFetcher(price=50010.0, ts=SIG_TS - pd.Timedelta(minutes=10))),
    "price moved +30% (bad data)": make_bot({"simulate_entry_delay": True}, mode="optimistic",
                                            fetcher=FakeFetcher(price=65000.0, ts=SIG_TS + pd.Timedelta(minutes=5))),
    "price already through the stop at fill time": make_bot({"simulate_entry_delay": True}, mode="optimistic",
                                                            fetcher=FakeFetcher(price=49400.0, ts=SIG_TS + pd.Timedelta(minutes=5))),
    "price already through the target at fill time": make_bot({"simulate_entry_delay": True}, mode="optimistic",
                                                              fetcher=FakeFetcher(price=51600.0, ts=SIG_TS + pd.Timedelta(minutes=5))),
}
for label, bot in cases.items():
    bot._execute(EXPERT, make_risk())
    check(f"delay + {label}: REJECTED fail-closed, zero fills/positions/journal/db/persist", rejected(bot, stage="simulation"))
qe.SHUTDOWN_EVENT.set()
sd = make_bot({"simulate_entry_delay": True}, mode="stress", fetcher=FakeFetcher(price=50010.0, ts=SIG_TS + pd.Timedelta(minutes=5)))
t0 = time.time(); sd._execute(EXPERT, make_risk()); took = time.time() - t0
qe.SHUTDOWN_EVENT.clear()
check("shutdown during the entry delay aborts at once (no 5 s sleep) and rejects the entry",
      took < 1.0 and rejected(sd, stage="simulation", contains="shutdown"))
for name, fn in (("DataFetcher.fetch_latest_observation", qe.DataFetcher.fetch_latest_observation),):
    check(f"{name} exists on the real fetcher (the old call fetcher.fetch() had no arguments and could never succeed)", callable(fn))
fcfg = {**qe.CONFIG, "dry_run": True}
fx = qe.DataFetcher(fcfg)
idx = pd.DatetimeIndex([SIG_TS, SIG_TS + pd.Timedelta(minutes=5)])
fx._raw_fetch = lambda s, tf, n: pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": [50100.0, 50123.0], "volume": 1.0}, index=idx)
o = fx.fetch_latest_observation("BTC/USDT", "5m")
check("real DataFetcher returns the latest price and its candle timestamp", o["price"] == 50123.0 and o["candle_ts"] == idx[-1])
fx._cache["BTC/USDT:5m"] = pd.DataFrame({"close": [1.0]}, index=idx[:1])      # a stale cache that fetch() would fall back to
fx._raw_fetch = lambda s, tf, n: (_ for _ in ()).throw(ConnectionError("down"))
check("it NEVER falls back to a stale cache: a failed read raises", raises(ConnectionError, fx.fetch_latest_observation, "BTC/USDT", "5m"))
fx._raw_fetch = lambda s, tf, n: pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": [float("nan")], "volume": 1.0}, index=idx[:1])
check("it rejects a NaN price", raises(ValueError, fx.fetch_latest_observation, "BTC/USDT", "5m"))

# ══ E. fail-closed: simulator exceptions (F-03) ════════════════════════════
print("=" * 70); print("E -- simulator exceptions fail closed (F-03)"); print("=" * 70)
fix_jitter(1.0)


def boom(*a, **k):
    raise RuntimeError("simulated simulator crash")


e1 = make_bot(); e1.exec_sim.simulate_fill = boom
e1._execute(EXPERT, make_risk())
r = e1.last_execution_rejection
check("simulate_fill raises -> NO fill, NO position, NO journal/db/persist/guardian/risk changes", rejected(e1, stage="simulation"))
check("structured record: reason, stage, error type/text, symbol, signal, intended price, units, volatility input",
      r["reason"] == "execution_simulation_failed" and r["error_type"] == "RuntimeError"
      and "simulator crash" in r["error"] and r["symbol"] == "BTC/USDT" and r["signal"] == "BUY"
      and r["intended_price"] == 50000.0 and r["units"] == 0.01 and r["atr_fraction"] == 0.002
      and r["execution_mode"] == "normal" and "ts" in r)
lines = [json.loads(x) for x in open(os.path.join("logs", "execution_rejections.jsonl"), encoding="utf-8")]
check("the same record is persisted to logs/execution_rejections.jsonl", lines and lines[-1]["error_type"] == "RuntimeError"
      and lines[-1]["intended_price"] == 50000.0)
check("the broker was never asked to fill (no ideal-price fallback)", len(e1.broker._fills) == 0)
check("rejection counter increments", getattr(e1, "execution_rejections_total", 0) == 1)
e1.exec_sim = qe.ExecutionSimulator("normal")
e1._execute(EXPERT, make_risk())
check("recoverable: with a healthy simulator the very next attempt fills normally", e1._active_trade is not None
      and e1.last_execution_rejection is None)

e2 = make_bot(); e2.exec_sim = None; e2._execute(EXPERT, make_risk())
check("no simulator configured -> rejected (never an ideal-price fill)", rejected(e2, stage="simulator_unavailable"))
e3 = make_bot(); e3.exec_sim.simulate_fill = lambda **k: {"slippage_pct": 0.1}      # missing fill_price
e3._execute(EXPERT, make_risk())
check("malformed simulator output (missing fill_price) -> rejected", rejected(e3, stage="simulation"))
e4 = make_bot(); e4.exec_sim.simulate_fill = lambda **k: {"fill_price": float("nan"), "slippage_pct": 0.1}
e4._execute(EXPERT, make_risk())
check("simulator returning a NaN fill price is REJECTED (never becomes a position with a NaN entry)",
      rejected(e4, stage="simulation", contains="fill"))
e4b = make_bot(); e4b.exec_sim.simulate_fill = lambda **k: {"fill_price": -5.0, "slippage_pct": 0.1}
e4b._execute(EXPERT, make_risk())
check("a non-positive simulated fill price is REJECTED", rejected(e4b, stage="simulation", contains="fill"))
e4c = make_bot(); e4c.exec_sim.simulate_fill = lambda **k: {"fill_price": 50010.0, "slippage_pct": float("nan")}
e4c._execute(EXPERT, make_risk())
check("a NaN slippage figure is REJECTED (the recorded cost would be meaningless)", rejected(e4c, stage="simulation", contains="slippage"))
e5 = make_bot(); e5._last_df = None; e5._execute(EXPERT, make_risk())
check("no feature row for the volatility input -> rejected", rejected(e5, stage="simulation", contains="volatility"))
for label, val in (("NaN", float("nan")), ("missing", None), ("string", "x"), ("ratio 3.0 (not a fraction)", 3.0), ("negative", -0.1)):
    eb = make_bot(atr_pct=val); eb._execute(EXPERT, make_risk())
    check(f"ATR input {label} -> rejected, nothing filled", rejected(eb, stage="simulation"))
e6 = make_bot()
e6.broker = types.SimpleNamespace(place_order=lambda *a, **k: {"success": False, "error": "broker said no"}, _fills=[])
e6._execute(EXPERT, make_risk())
check("broker refusal is recorded as a structured rejection and changes nothing",
      e6.last_execution_rejection and e6.last_execution_rejection["stage"] == "broker_refused"
      and e6._active_trade is None and len(e6.meta_labeler.calls) == 0 and len(e6.trade_db.calls) == 0)

# worker boundary reports the specific reason, not a generic one
w = ms.SymbolWorker.__new__(ms.SymbolWorker)
w.symbol = "BTC/USDT"
fb = types.SimpleNamespace(_active_trade=None, _active_signal_id=None,
                           risk=types.SimpleNamespace(sizer=types.SimpleNamespace(risk_pct=0.0),
                                                      evaluate=lambda df, ex, sym: make_risk()),
                           cfg={}, alerts=Counter(), last_execution_rejection=None)


def fake_execute(expert, risk):
    fb.last_execution_rejection = {"reason": "execution_simulation_failed", "error": "boom"}


fb._execute = fake_execute
fb.risk.evaluate = lambda df, ex, sym: types.SimpleNamespace(trade_allowed=True, protection_reason="")
res = w._execute_locked(fb, {"df": None, "expert": EXPERT}, 0.5)
check("SymbolWorker surfaces 'execution_simulation_failed: ...' (and the record) instead of a generic message",
      res["executed"] is False and "execution_simulation_failed" in res["reason"] and "boom" in res["reason"]
      and res["rejection"]["error"] == "boom")
free_jitter()

# ══ G. cold-start position sizing (found during the RC2 fixture run) ═══════
print("=" * 70); print("G -- a fresh paper account must not size to ~zero"); print("=" * 70)
row = pd.DataFrame({"close": [30000.0], "atr14": [60.0], "atr_ratio": [1.0]})
EXP = {"final_signal": "BUY", "direction": 1, "confidence": 80.0}


def sized(total_trades, total_wins):
    rm = qe.RiskManager({**qe.CONFIG, "dry_run": True})
    rm.account.total_trades, rm.account.total_wins = total_trades, total_wins
    return rm.evaluate(row, EXP)


fresh = sized(0, 0)
check("fresh account (0 trades): trade allowed and sized from the neutral prior, NOT ~zero",
      fresh.trade_allowed and fresh.position_size_usd > 100 and fresh.position_size_units > 0.001)
check("after 1 early loss (1 trade, 0 wins) the size is still the prior, not locked at zero",
      sized(1, 0).position_size_usd == fresh.position_size_usd)
check("9 trades, 0 wins: still below the 10-trade minimum -> prior", sized(9, 0).position_size_usd == fresh.position_size_usd)
losing = sized(20, 4)
check("an ESTABLISHED losing record (20 trades, 20% wins) still shrinks the size to zero (risk reduction preserved)",
      losing.position_size_usd == 0 or losing.position_size_units <= 0.000001 or not losing.trade_allowed)
winning = sized(20, 13)
check("an established winning record (65%) sizes normally", winning.position_size_usd > 100)
rm_cfg = qe.RiskManager({**qe.CONFIG, "dry_run": True, "kelly_min_trades": 30})
rm_cfg.account.total_trades, rm_cfg.account.total_wins = 20, 4
check("kelly_min_trades is configurable (30): 20 trades still count as 'no history'",
      rm_cfg.evaluate(row, EXP).position_size_usd == fresh.position_size_usd)

print("=" * 70)
if FAILURES:
    print(f"RESULT: {len(FAILURES)} FAILURE(S):")
    for x in FAILURES:
        print("  -", x)
    sys.exit(1)
print("ALL TESTS PASSED")
sys.exit(0)
