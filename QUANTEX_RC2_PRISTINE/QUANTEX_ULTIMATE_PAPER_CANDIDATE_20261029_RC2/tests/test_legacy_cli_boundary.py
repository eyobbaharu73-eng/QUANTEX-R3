"""
tests/test_legacy_cli_boundary.py

The legacy single-symbol CLI (`python quantex_engine.py`) used to start a live
loop with NO closed-candle gate. Release rule: that unsupported path REFUSES to
run (clear message, exit code 2, no startup side effects), real/testnet flags
are refused up front, and every other place that consumes fetched candles
outside the production SymbolWorker (startup training frame, offline CLI modes)
uses the same closed-candle finalization the worker applies.
"""
import sys, os, shutil, subprocess, inspect, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
S = "/tmp/test_legacy_cli_scratch"; shutil.rmtree(S, ignore_errors=True); os.makedirs(S); os.chdir(S)
import numpy as np, pandas as pd, logging
import quantex_engine as qe, multi_symbol as ms

FAILURES = []
def check(label, cond):
    print(f"[{'PASS' if cond else 'FAIL'}] {label}")
    if not cond: FAILURES.append(label)

ENV = {k: v for k, v in os.environ.items() if not k.startswith("QUANTEX_")}

def cli(*args):
    t = time.time()
    r = subprocess.run([sys.executable, os.path.join(ROOT, "quantex_engine.py"), *args],
                       cwd=S, env=ENV, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout, r.stderr, time.time() - t

print("=" * 70); print("1 -- the legacy live loop refuses to start"); print("=" * 70)
rc, out, err, dt = cli()
check("no-argument run exits with code 2", rc == 2)
check("the message says it is refused, names the missing closed-candle gate and points to app.py",
      "REFUSED" in err and "closed-candle gate" in err and "app.py" in err)
check("it refused BEFORE startup: no models/, brain_data/ or state/ directory was created",
      not any(os.path.exists(os.path.join(S, d)) for d in ("models", "brain_data", "state")))
check("it refused quickly (no data fetch / training happened)", dt < 60)

print("=" * 70); print("2 -- real/testnet flags are refused up front"); print("=" * 70)
for flag in (["--live"], ["--testnet"], ["--live", "--demo"]):
    rc, out, err, _ = cli(*flag)
    check(f"{' '.join(flag)}: exit code 2 with a paper-only refusal",
          rc == 2 and "REFUSED" in err and "paper-only" in err)
    check(f"{' '.join(flag)}: no 'real money' / 'LIVE EXECUTION ENABLED' banner or 5-second countdown was shown",
          "real money" not in (out + err).lower() and "live execution enabled" not in (out + err).lower()
          and "proceeding anyway" not in (out + err).lower())

print("=" * 70); print("3 -- calling run() programmatically is refused too"); print("=" * 70)
logging.getLogger().setLevel(logging.CRITICAL)
bot = qe.QuantexUltimate(dict(qe.CONFIG))
try:
    bot.run()
    check("QuantexUltimate.run() raises LegacyLoopUnsupportedError", False)
except qe.LegacyLoopUnsupportedError as exc:
    check("QuantexUltimate.run() raises LegacyLoopUnsupportedError naming app.py", "app.py" in str(exc))
check("...and the bot was never marked running", not getattr(bot, "running", False))

print("=" * 70); print("4 -- _get_closed_data(): a forming candle is removed, a closed one is kept"); print("=" * 70)
def frame(last_open_age_s, n=400):
    now = pd.Timestamp.utcnow()
    last_open = now - pd.Timedelta(seconds=last_open_age_s)
    idx = pd.date_range(end=last_open, periods=n, freq="5min")
    p = np.linspace(100, 110, n)
    return pd.DataFrame({"open": p, "high": p + 1, "low": p - 1, "close": p, "volume": 1.0}, index=idx)

cfg = dict(qe.CONFIG); cfg["timeframe"] = "5m"
bot = qe.QuantexUltimate(cfg); bot.fetcher = qe.DataFetcher(cfg)
forming = frame(30)            # newest candle opened 30 s ago, closes in 4.5 min -> still forming
bot._get_data = lambda: forming.copy()
got = bot._get_closed_data()
check("forming newest candle is dropped (exactly one row)", len(got) == len(forming) - 1
      and got.index[-1] == forming.index[-2])
closed = frame(600)            # newest candle opened 10 min ago -> closed
bot._get_data = lambda: closed.copy()
got = bot._get_closed_data()
check("an already-closed newest candle is kept untouched", len(got) == len(closed) and got.index[-1] == closed.index[-1])
bot._get_data = lambda: None
check("no data in -> None out (no crash)", bot._get_closed_data() is None)

print("=" * 70); print("5 -- every offline CLI mode consumes the FINALIZED data"); print("=" * 70)
calls = {"closed": 0}
def tripwire(): raise AssertionError("unfinalized _get_data() used by an offline CLI mode")
for name in ("run_demo", "run_backtest", "run_retrain", "run_replay"):
    b = qe.QuantexUltimate(dict(qe.CONFIG))
    calls["closed"] = 0
    def closed_none():
        calls["closed"] += 1
        return None
    b._get_data = tripwire
    b._get_closed_data = closed_none
    try:
        getattr(b, name)()
        ok, why = True, ""
    except AssertionError as exc:
        ok, why = False, str(exc)
    check(f"{name}: reads candles via _get_closed_data() exactly once and never via raw _get_data() {why}",
          ok and calls["closed"] == 1)
src = inspect.getsource(qe.QuantexUltimate.run_compare_versions)
check("run_compare_versions (interactive, needs saved snapshots; STRUCTURAL check only): uses _get_closed_data",
      "_get_closed_data()" in src and "self._get_data()" not in src)

print("=" * 70); print("6 -- startup() trains on a frame that excludes the forming candle"); print("=" * 70)
def mk(seed, age_s, n=700):
    r = np.random.default_rng(seed)
    last_open = pd.Timestamp.utcnow() - pd.Timedelta(seconds=age_s)
    idx = pd.date_range(end=last_open, periods=n, freq="5min")
    p = np.maximum(30000 + np.cumsum(r.normal(0, 15, n)), 1000)
    return pd.DataFrame({"open": p + r.normal(0, 5, n), "high": p + r.uniform(0, 20, n),
                         "low": p - r.uniform(0, 20, n), "close": p, "volume": r.uniform(10, 100, n)}, index=idx)

captured = {}
orig_train, orig_fetch = qe.MetaModel.train, qe.DataFetcher.fetch
def spy_train(self, df, *a, **k):
    captured["last"] = df.index[-1]; return orig_train(self, df, *a, **k)

def run_startup(age_s, tag):
    d = mk(11, age_s)
    qe.DataFetcher.fetch = lambda self, s, t, l: d.tail(l).copy()
    qe.MetaModel.train = spy_train
    captured.clear()
    try:
        cfgw = ms.build_symbol_cfg(dict(qe.CONFIG, min_candles=300, candle_limit=700, train_splits=3),
                                   "BTC/USDT", "5m", max_risk_per_trade_pct=0.5)
        with ms.root_workdir():
            db = qe.TradeDatabase(); j = qe.TradeJournalAI()
            pg = qe.PortfolioExposureGuardian({**cfgw, "max_group_exposure_pct": 3.0, "max_total_risk": 2.0})
        ms._make_absolute_singleton_paths(db, j, pg)
        w = ms.SymbolWorker("BTC/USDT", cfgw, ms._CandleGate(5))
        ok = w.startup(db, j, pg)
        w.shutdown()
        return ok, d
    finally:
        qe.MetaModel.train = orig_train; qe.DataFetcher.fetch = orig_fetch

ok, d = run_startup(30, "forming")
check("startup() with a forming newest candle completes", ok is True)
check("the initial training frame ENDS ONE CANDLE EARLIER than the fetched data (forming candle excluded)",
      captured.get("last") == d.index[-2])
shutil.rmtree(os.path.join(S, "state"), ignore_errors=True)
ok, d = run_startup(600, "closed")
check("control: with a closed newest candle nothing is dropped from the training frame",
      ok is True and captured.get("last") == d.index[-1])

print("=" * 70)
if FAILURES:
    print(f"RESULT: {len(FAILURES)} FAILURE(S):"); [print("  -", f) for f in FAILURES]; sys.exit(1)
print("ALL TESTS PASSED"); sys.exit(0)
