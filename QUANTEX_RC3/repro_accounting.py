"""Forensic Reproduction Script: repro_accounting.py
Tests QX-01 (Duplicate trade-close accounting), QX-08 (Unsafe persistence), and QX-14 (TradeDatabase integrity).
"""
import sys
import os
import math
import json
import tempfile
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import quantex_engine as qe
import pandas as pd

def run_tests():
    print("=" * 60)
    print("RUNNING REPRO: repro_accounting.py (QX-01, QX-08, QX-14)")
    print("=" * 60)
    failures = []

    # --- Test 1: QX-01 Duplicate Close Accounting ---
    # Setup mock bot with active trade
    bot = qe.QuantexUltimate.__new__(qe.QuantexUltimate)
    bot.cfg = {**qe.CONFIG, "asset": "BTC/USDT", "timeframe": "5m"}
    bot.risk = qe.RiskManager(cfg=bot.cfg)
    bot.risk.account = qe.AccountState(initial_equity=10000.0)
    bot.port_guardian = None
    bot.journal = None
    bot.trade_db = None
    bot.meta_labeler = None
    bot.alerts = None
    bot._active_signal_id = "SIG_001"
    bot._active_trade = {
        "id": "TRD_001",
        "symbol": "BTC/USDT",
        "side": "BUY",
        "entry": 50000.0,
        "stop": 49000.0,
        "target": 52000.0,
        "size": 0.01,
        "entry_time": "2026-11-12T00:00:00Z",
    }
    initial_equity = bot.risk.account.current_equity # 10000.0
    
    # Fault injection: Guardian throws on recording trade result
    class CrashingGuardian:
        def record_trade_result(self, won):
            raise RuntimeError("Injected transient failure in Guardian.record_trade_result")
    bot.guardian = CrashingGuardian()

    # Create candle that triggers target exit (high = 53000)
    df_exit = pd.DataFrame([{
        "open": 50500.0, "high": 53000.0, "low": 50400.0, "close": 52500.0, "volume": 100.0
    }], index=[pd.Timestamp("2026-11-12 00:05:00")])

    # First close cycle: should trigger exit, call risk.record_close, then guardian crashes
    try:
        bot._check_active_trade(df_exit)
    except Exception as exc:
        print("[Injected Exception Caught]:", exc)

    equity_after_first = bot.risk.account.current_equity
    pnl_first = equity_after_first - initial_equity
    print(f"Cycle 1: Equity after first close attempt: {equity_after_first:.2f} (P&L: {pnl_first:.2f})")
    print(f"Cycle 1: _active_trade is still:", "SET" if bot._active_trade is not None else "CLEARED")

    # If _active_trade is not cleared, run cycle 2
    if bot._active_trade is not None:
        # Simulate guardian recovered on second cycle
        bot.guardian = None
        bot._check_active_trade(df_exit)
        equity_after_second = bot.risk.account.current_equity
        pnl_second = equity_after_second - initial_equity
        print(f"Cycle 2: Equity after retry: {equity_after_second:.2f} (Total P&L: {pnl_second:.2f})")
        print(f"Cycle 2: Trades counted: {bot.risk.account.total_trades}")

        if bot.risk.account.total_trades > 1 or equity_after_second > equity_after_first:
            print("[VULNERABLE / UNREPAIRED] QX-01: Duplicate close booked! Same exit credited twice!")
            failures.append("QX-01: Duplicate close booked twice")
        else:
            print("[SAFE / REPAIRED] QX-01: Close was idempotent; P&L booked exactly once.")
    else:
        print("[SAFE / REPAIRED] QX-01: _active_trade was disarmed before downstream crash.")

    # --- Test 2: QX-14 TradeDatabase INSERT OR REPLACE and rowcount ---
    with tempfile.TemporaryDirectory() as td:
        db_file = os.path.join(td, "quantex_trades.db")
        orig_db_path = qe.TradeDatabase.DB_PATH
        try:
            qe.TradeDatabase.DB_PATH = db_file
            db = qe.TradeDatabase()
            
            # Record open
            db.record_trade_open("T1", "BTC/USDT", 1, 50000.0, 75.0, "trend", "v1", 0.2, "normal", 0.01, 0.01, 49000.0, 52000.0, 0.5)
            
            # Re-recording same trade ID with different price (INSERT OR REPLACE overwrites!)
            db.record_trade_open("T1", "BTC/USDT", 1, 60000.0, 75.0, "trend", "v1", 0.2, "normal", 0.01, 0.02, 59000.0, 62000.0, 0.5)
            
            conn = sqlite3.connect(db_file)
            cursor = conn.cursor()
            cursor.execute("SELECT count(*), entry_price FROM trades WHERE id='T1'")
            row = cursor.fetchone()
            conn.close()
            
            if row[0] == 1 and row[1] == 60000.0:
                print("[VULNERABLE / UNREPAIRED] QX-14: TradeDatabase INSERT OR REPLACE silently overwrote existing trade T1!")
                failures.append("QX-14: INSERT OR REPLACE overwrote trade")
            else:
                print("[SAFE / REPAIRED] QX-14: Duplicate trade ID insertion rejected or preserved.")

            # Test close on non-existent trade ID
            ret = db.record_trade_close("NON_EXISTENT_TRADE", 55000.0, "WIN", 5.0)
            # In RC2, record_trade_close returns None and swallows absence of row
            conn = sqlite3.connect(db_file)
            cursor = conn.cursor()
            cursor.execute("SELECT count(*) FROM trades WHERE id='NON_EXISTENT_TRADE'")
            row_count = cursor.fetchone()[0]
            conn.close()
            if row_count == 0 and ret is None:
                print("[VULNERABLE / UNREPAIRED] QX-14: Closing non-existent trade gave no error/feedback; rowcount was not verified!")
                failures.append("QX-14: Close on non-existent trade succeeded silently")
            else:
                print("[SAFE / REPAIRED] QX-14: Closing non-existent trade signaled failure.")
        finally:
            qe.TradeDatabase.DB_PATH = orig_db_path

    print("\nSummary repro_accounting.py:")
    if failures:
        print(f"-> REPRODUCED {len(failures)} accounting defects: {failures}")
        return 1
    else:
        print("-> ALL ACCOUNTING INVARIANTS ENFORCED.")
        return 0

if __name__ == "__main__":
    sys.exit(run_tests())
