"""
tests/test_paper_accounting.py

Paper accounting + position lifecycle, exercised on a REAL bot object built
through the production SymbolWorker path (only the network fetch is mocked).

Regression tests for five defects found by probing the previous release:
  1. SHORT P&L had no direction sign (wins recorded as losses and vice versa)
  2. a candle touching both stop and target counted as a WIN
  3. a gap through the stop filled at the stop price
  4. no fees anywhere
  5. no exit slippage / only the newest candle was ever examined

NOTE ON WHAT THIS PROVES: the entry-to-exit test near the bottom drives
bot._execute() with a hand-built RiskReport. That is a CONTROLLED FIXTURE:
it proves execution/accounting MECHANICS only. It is NOT a strategy-generated
trade and is never evidence about strategy quality or profitability.
"""
import sys, os, shutil, sqlite3, logging
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRATCH = "/tmp/test_paper_accounting_scratch"
shutil.rmtree(SCRATCH, ignore_errors=True); os.makedirs(SCRATCH); os.chdir(SCRATCH)

import numpy as np, pandas as pd
import quantex_engine as qe, multi_symbol as ms

FAILURES = []
def check(label, cond):
    print(f"[{'PASS' if cond else 'FAIL'}] {label}")
    if not cond: FAILURES.append(label)
def near(a, b, tol=1e-6): return abs(a - b) <= tol

def ohlcv(seed, n=700):
    r = np.random.default_rng(seed); now = pd.Timestamp.utcnow().floor("5min")
    idx = pd.date_range(end=now, periods=n, freq="5min", tz="UTC")
    p = np.maximum(30000 + np.cumsum(r.normal(0, 15, n)), 1000)
    return pd.DataFrame({"open": p + r.normal(0, 5, n), "high": p + r.uniform(0, 20, n),
                         "low": p - r.uniform(0, 20, n), "close": p,
                         "volume": r.uniform(10, 100, n)}, index=idx)

ORIG = qe.DataFetcher.fetch
qe.DataFetcher.fetch = lambda self, s, t, l: ohlcv(7, max(l, 700)).tail(l)

def build_worker():
    cfg = ms.build_symbol_cfg(dict(qe.CONFIG, min_candles=300, candle_limit=700, train_splits=3),
                              "BTC/USDT", "5m", max_risk_per_trade_pct=0.5)
    with ms.root_workdir():
        db = qe.TradeDatabase(); j = qe.TradeJournalAI()
        pg = qe.PortfolioExposureGuardian({**cfg, "max_group_exposure_pct": 3.0, "max_total_risk": 2.0})
    ms._make_absolute_singleton_paths(db, j, pg)
    w = ms.SymbolWorker("BTC/USDT", cfg, ms._CandleGate(5))
    assert w.startup(db, j, pg), "worker failed to start"
    return w, db, j, pg, cfg

def candle(ts, o, h, l, c):
    return pd.DataFrame({"open": [o], "high": [h], "low": [l], "close": [c], "volume": [1.0]},
                        index=[pd.Timestamp(ts)])

try:
    w, db, j, pg, cfg = build_worker(); bot = w.bot
    logging.getLogger().setLevel(logging.CRITICAL)
    FEE = bot._fee_rate(); SLIP = bot._exit_slippage()
    check("fee/slippage come from the existing config (bt_commission / bt_slippage)",
          near(FEE, qe.CONFIG["bt_commission"]) and near(SLIP, qe.CONFIG["bt_slippage"]))

    def run(direction, entry, stop, target, df, size=1.0, extra=None):
        t = {"direction": direction, "entry": entry, "stop": stop, "target": target, "size_units": size}
        if extra: t.update(extra)
        bot._active_trade = t; bot._active_signal_id = f"acct-{np.random.randint(1e9)}"
        e0 = bot.risk.account.current_equity
        bot._check_active_trade(df)
        return bot.risk.account.current_equity - e0, bot._active_trade

    print("=" * 70); print("1 -- direction-correct, fee-aware P&L (defect 1 + 4)"); print("=" * 70)
    d, left = run(1, 100, 95, 110, candle("2026-01-01", 100, 111, 99, 105))
    check("LONG take-profit: net = gross 10 - fees", near(d, 10 - FEE * (100 + 110)) and left is None)
    d, _ = run(1, 100, 95, 110, candle("2026-01-01", 100, 101, 94, 96))
    stop_fill = 95 * (1 - SLIP)
    check("LONG stop-loss: fills at stop minus adverse slippage, net of fees",
          near(d, (stop_fill - 100) - FEE * (100 + stop_fill)))
    d, _ = run(-1, 100, 105, 90, candle("2026-01-01", 100, 101, 89, 95))
    check("SHORT take-profit is a POSITIVE result (was inverted)", d > 0 and near(d, 10 - FEE * (100 + 90)))
    d, _ = run(-1, 100, 105, 90, candle("2026-01-01", 100, 106, 99, 104))
    stop_fill = 105 * (1 + SLIP)
    check("SHORT stop-loss is a NEGATIVE result (was inverted)",
          d < 0 and near(d, (100 - stop_fill) - FEE * (100 + stop_fill)))

    print("=" * 70); print("2 -- conservative same-candle and gap handling (defect 2 + 3)"); print("=" * 70)
    d, _ = run(1, 100, 95, 110, candle("2026-01-01", 100, 111, 94, 100))
    check("candle touching BOTH stop and target resolves as a LOSS", d < 0)
    d, _ = run(1, 100, 95, 110, candle("2026-01-01", 90, 92, 88, 91))
    gap_fill = 90 * (1 - SLIP)
    check("gap open below the stop fills at the OPEN (worse than the stop)",
          near(d, (gap_fill - 100) - FEE * (100 + gap_fill)) and d < -5)
    d, left = run(1, 100, 95, 110, candle("2026-01-01", 100, 104, 97, 102))
    check("no level touched -> position stays open, P&L unchanged", d == 0 and left is not None)

    print("=" * 70); print("3 -- a skipped scan cycle cannot hide a stop touch (defect 5)"); print("=" * 70)
    idx = pd.date_range("2026-01-01 00:00", periods=4, freq="5min", tz="UTC")
    df4 = pd.DataFrame({"open": [100, 100, 100, 105], "high": [101, 102, 101, 107],
                        "low": [99, 94, 99, 104], "close": [100, 96, 100, 106],
                        "volume": [1.0] * 4}, index=idx)
    d, left = run(1, 100, 95, 110, df4, extra={"last_checked_ts": str(idx[0])})
    check("stop touched in a MIDDLE candle is found although the newest candle is fine",
          d < 0 and left is None)
    d, left = run(1, 100, 95, 110, df4, extra={"last_checked_ts": str(idx[-1])})
    check("candles at/before last_checked_ts are never re-evaluated", d == 0 and left is not None)

    print("=" * 70); print("4 -- persistence: DB columns + restart restore"); print("=" * 70)
    con = db._conn
    have = {r[1] for r in con.execute("PRAGMA table_info(trades)").fetchall()}
    check("trades table has the new accounting columns",
          {"size_units", "entry_fee", "exit_fee", "gross_pnl", "net_pnl", "exit_reason"} <= have)

    with ms.symbol_workdir("BTC/USDT"):
        bot._active_trade = {"direction": 1, "entry": 100.0, "stop": 95.0, "target": 110.0,
                             "size_units": 2.0, "last_checked_ts": "2026-01-01 00:00:00+00:00",
                             "entry_fee": 0.2, "risk_pct_pct": 0.5}
        bot._active_signal_id = "restore-me"
        bot._persist_active_trade()
        saved = os.path.exists(bot._ACTIVE_TRADE_FILE)
        bot._active_trade = None; bot._active_signal_id = None
        bot._restore_active_trade()
        check("open position is written to disk and restored after a 'restart'",
              saved and bot._active_trade is not None and bot._active_signal_id == "restore-me"
              and bot._active_trade["size_units"] == 2.0)
        bot._clear_active_trade_file(); bot._active_trade = None
        check("closing removes the persisted state file", not os.path.exists(bot._ACTIVE_TRADE_FILE))
        with open(bot._ACTIVE_TRADE_FILE, "w") as f: f.write("{not json")
        bot._restore_active_trade()
        check("corrupt state file is QUARANTINED, never trusted, never silently dropped",
              bot._active_trade is None and os.path.exists(bot._ACTIVE_TRADE_FILE + ".corrupt")
              and not os.path.exists(bot._ACTIVE_TRADE_FILE))
        with open(bot._ACTIVE_TRADE_FILE, "w") as f:
            f.write('{"trade": {"direction": 1, "entry": -5, "stop": 1, "target": 2, "size_units": 1}, "signal_id": "x"}')
        bot._restore_active_trade()
        check("implausible state (negative price) is rejected and quarantined",
              bot._active_trade is None)
        with open(bot._ACTIVE_TRADE_FILE, "w") as f:
            f.write('{"asset": "ETH/USDT", "signal_id": "x", "trade": {"direction": 1, "entry": 100,'
                    ' "stop": 95, "target": 110, "size_units": 1}}')
        bot._restore_active_trade()
        check("a persisted position belonging to ANOTHER asset is never restored into this bot",
              bot._active_trade is None and os.path.exists(bot._ACTIVE_TRADE_FILE + ".corrupt"))

    print("=" * 70); print("5 -- FIXTURE (mechanics only): _execute -> fill -> position -> exit -> DB -> equity"); print("=" * 70)
    # Hand-built RiskReport: NOT strategy-generated. Proves mechanics only.
    df = bot._get_data(); df, _, _ = w.candle_gate.enforce(df, "5m"); bot._last_df = df
    last_close = float(df.iloc[-1]["close"])
    rr = qe.RiskReport(trade_allowed=True, entry_price=last_close, stop_price=last_close * 0.99,
                       target_price=last_close * 1.02, position_size_units=0.01,
                       risk_reward_ratio=2.0)
    expert = {"final_signal": "BUY", "confidence": 70.0, "direction": 1, "regime": "trend"}
    bot._active_trade = None; e0 = bot.risk.account.current_equity
    with ms.symbol_workdir("BTC/USDT"):          # exactly how production calls it
        bot._execute(expert, rr)
        persisted_after_open = os.path.exists(bot._ACTIVE_TRADE_FILE)
    t = bot._active_trade
    check("FIXTURE: _execute opened a position with an adverse-or-equal simulated entry fill",
          t is not None and t["entry"] >= last_close - 1e-9)
    check("FIXTURE: position records size, stop, target, entry fee and last-checked candle",
          t is not None and t["size_units"] > 0 and t["entry_fee"] > 0 and t["last_checked_ts"])
    check("FIXTURE: the open position was persisted to the per-symbol state dir",
          persisted_after_open)
    nxt = df.index[-1] + pd.Timedelta("5min")
    tp_candle = candle(nxt, t["entry"], t["target"] * 1.001, t["entry"] * 0.999, t["target"])
    fees0 = getattr(bot, "_fees_paid_total", 0.0)
    with ms.symbol_workdir("BTC/USDT"):
        existed_before_exit = os.path.exists(bot._ACTIVE_TRADE_FILE)
        bot._check_active_trade(tp_candle)
        gone = existed_before_exit and not os.path.exists(bot._ACTIVE_TRADE_FILE)
    net_expected = (t["target"] - t["entry"]) * t["size_units"] - FEE * (t["entry"] + t["target"]) * t["size_units"]
    check("FIXTURE: take-profit exit closes the position", bot._active_trade is None and gone)
    check("FIXTURE: equity moved by exactly the NET P&L (fills, both fees)",
          near(bot.risk.account.current_equity - e0, net_expected, 1e-6))
    row = db._conn.execute("SELECT exit_reason, net_pnl, gross_pnl, exit_fee, entry_fee, size_units, result "
                           "FROM trades WHERE size_units IS NOT NULL ORDER BY time_open DESC LIMIT 1").fetchone()
    check("FIXTURE: journal row persisted with TP, gross, fees, net and size",
          row is not None and row[0] == "TP" and near(row[1], net_expected, 1e-6) and row[6] == "WIN"
          and row[3] > 0 and row[4] > 0)
    check("FIXTURE: fees_paid_total accumulates both fees",
          near(bot._fees_paid_total - fees0, FEE * (t["entry"] + t["target"]) * t["size_units"], 1e-6))

    print("=" * 70); print("6 -- observability snapshot (mandate #11)"); print("=" * 70)
    snap = w.status_snapshot()
    need = ["mode", "data_source", "timeframe", "last_candle_ts", "position", "model", "equity",
            "realized_pnl", "unrealized_pnl", "fees_paid", "status", "cycles_completed", "last_signal"]
    check("snapshot exposes every required field", all(k in snap for k in need))
    check("snapshot reports paper mode explicitly",
          snap["mode"]["dry_run"] is True and snap["mode"]["testnet"] is False
          and snap["mode"]["market_data_mode"] == "public" and snap["mode"]["broker_mode"] == "paper")
    check("snapshot reports the model lifecycle state", snap["model"]["state"] in ("trained", "loaded"))
    check("snapshot has no observability_error", "observability_error" not in snap)
    w.shutdown()
finally:
    qe.DataFetcher.fetch = ORIG

print("=" * 70)
if FAILURES:
    print(f"RESULT: {len(FAILURES)} FAILURE(S):"); [print("  -", f) for f in FAILURES]; sys.exit(1)
print("ALL TESTS PASSED"); sys.exit(0)
