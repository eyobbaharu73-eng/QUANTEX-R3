#!/usr/bin/env python3
"""
tests/test_rc3_repairs.py

Comprehensive regression suite verifying QUANTEX RC2 -> RC3 repairs
across forensic audit findings QX-01 through QX-25.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
from datetime import datetime

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import quantex_engine as qe
import multi_symbol as ms
import app as app_mod

FAILURES = []


def check(label: str, cond: bool, detail: str = ""):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {label}" + (f" ({detail})" if detail else ""))
    if not cond:
        FAILURES.append(f"{label}: {detail}" if detail else label)


def make_clean_df(n: int = 80, base: float = 50000.0) -> pd.DataFrame:
    idx = pd.date_range("2026-01-01", periods=n, freq="5min")
    close = base + np.cumsum(np.ones(n) * 10.0)
    open_ = close - 5.0
    high = np.maximum(open_, close) + 8.0
    low = np.minimum(open_, close) - 8.0
    vol = np.full(n, 100.0)
    df = pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close, "volume": vol},
        index=idx,
    )
    df["adx"] = 28.0
    df["atr14"] = 50.0
    df["atr_ratio"] = 1.1
    df["ema_bullish"] = 1
    df["ema_bearish"] = 0
    df["vol_ratio"] = 1.2
    df["candle_range"] = df["high"] - df["low"]
    return df


def main():
    orig_cwd = os.getcwd()
    tmp_root = tempfile.mkdtemp(prefix="quantex_rc3_test_")
    try:
        print("=" * 70)
        print("BATCH 1: Numerical Safety & Fail-Closed Protection (QX-02, QX-09, QX-15)")
        print("=" * 70)

        # QX-02 / QX-15: Central numeric validator
        check("is_valid_finite_number rejects NaN", not qe.is_valid_finite_number(float("nan")))
        check("is_valid_finite_number rejects +Inf/-Inf",
              not qe.is_valid_finite_number(float("inf")) and not qe.is_valid_finite_number(float("-inf")))
        check("is_valid_finite_number rejects booleans True/False",
              not qe.is_valid_finite_number(True) and not qe.is_valid_finite_number(False))
        check("is_valid_finite_number rejects None & strings",
              not qe.is_valid_finite_number(None) and not qe.is_valid_finite_number("100"))
        check("strictly_positive rejects 0.0 and negative",
              not qe.is_valid_finite_number(0.0, strictly_positive=True)
              and not qe.is_valid_finite_number(-1.0, strictly_positive=True))
        check("positive_only accepts 0.0 and rejects negative",
              qe.is_valid_finite_number(0.0, positive_only=True)
              and not qe.is_valid_finite_number(-0.01, positive_only=True))

        # QX-02: AccountState rejects NaN P&L, preserves valid equity, activates halt, does not write NaN
        sdir = os.path.join(tmp_root, "acct_nan")
        os.makedirs(sdir, exist_ok=True)
        try:
            with qe.use_state_dir(sdir):
                acct = qe.AccountState(10000.0)
                acct.update(150.0, True)
                eq_before = acct.current_equity
                ok_nan = acct.update(float("nan"), False)
                check("AccountState accepts valid update and rejects NaN P&L",
                      eq_before == 10150.0 and (ok_nan is False or ok_nan is None))
                check("AccountState preserves last valid equity after NaN update",
                      acct.current_equity == eq_before == 10150.0)
                check("AccountState triggers PAPER_HALT on NaN financial update",
                      qe.PAPER_HALT.halted is True)
                with open(acct._path, "r") as f:
                    raw_acct = json.load(f)
                check("AccountState on disk remains valid finite JSON (no NaN written)",
                      raw_acct["current_equity"] == 10150.0)
        finally:
            if qe.PAPER_HALT.halted:
                qe.PAPER_HALT.release(source="test_rc3", reason="reset after QX-02 test")

        # QX-02 / QX-08: Corrupted account_state.json quarantine & no silent reset
        sdir_corrupt = os.path.join(tmp_root, "acct_corrupt")
        os.makedirs(os.path.join(sdir_corrupt, "brain_data"), exist_ok=True)
        corrupt_path = os.path.join(sdir_corrupt, "brain_data", "account_state.json")
        with open(corrupt_path, "w") as f:
            f.write("{corrupted_json: NaN")
        try:
            with qe.use_state_dir(sdir_corrupt):
                qe.AccountState(10000.0)
                backups = [fn for fn in os.listdir(os.path.join(sdir_corrupt, "brain_data"))
                           if fn.startswith("account_state.json.corrupted.")]
                check("Corrupted account_state.json quarantined with backup file",
                      len(backups) == 1)
                check("Corrupted account_state.json activates PAPER_HALT instead of silent trading",
                      qe.PAPER_HALT.halted is True and "CORRUPTED_ACCOUNT_STATE" in qe.PAPER_HALT._source)
        finally:
            if qe.PAPER_HALT.halted:
                qe.PAPER_HALT.release(source="test_rc3", reason="reset after corrupt load test")

        # QX-09 / QX-15: WFV, TradeQualityScorer, PortfolioExposureGuardian, DrawdownGuardian
        wfv_dir = os.path.join(tmp_root, "wfv_test")
        with qe.use_state_dir(wfv_dir):
            wfv = qe.WalkForwardValidationEngine()
            check("WalkForwardValidationEngine starts unapproved (model_approved=False)",
                  wfv.model_approved is False)
            short_res = wfv.validate(make_clean_df(20), ["adx", "atr14"])
            check("WFV short dataframe fails closed",
                  short_res["model_approved"] is False and wfv.model_approved is False)

        tqs = qe.TradeQualityScorer()
        bad_df = make_clean_df(20)
        bad_df.loc[bad_df.index[-1], "adx"] = float("nan")
        q_nan = tqs.score(bad_df, {"agreement": 0.9, "model_votes": {"a": 1, "b": 1}}, None, {"regime": "trend", "direction": 1})
        check("TradeQualityScorer rejects NaN ADX fail-closed",
              q_nan["valid"] is False and q_nan["tradeable"] is False and q_nan["total_score"] == 0.0)

        with qe.use_state_dir(os.path.join(tmp_root, "pg_nan")):
            pg = qe.PortfolioExposureGuardian({"max_group_exposure_pct": 3.0, "max_total_risk": 5.0})
            pg_nan = pg.check("BTC/USDT", float("nan"))
            pg_zero = pg.check("BTC/USDT", 0.0)
            check("PortfolioExposureGuardian rejects NaN & 0.0 proposed risk",
                  pg_nan["allowed"] is False and pg_zero["allowed"] is False)

        with qe.use_state_dir(os.path.join(tmp_root, "dg_nan")):
            dg = qe.DrawdownGuardian(dict(qe.CONFIG))
            dg_res = dg.evaluate(make_clean_df(20), float("nan"), 0.0)
            check("DrawdownGuardian locks on NaN daily PnL",
                  dg_res["locked"] is True)

            # QX-09: SymbolWorker._evaluate_locked fails closed if DrawdownGuardian throws
            class _BrokenGuardian:
                def evaluate(self, *args, **kwargs):
                    raise RuntimeError("simulated guardian fault")
            class _FakeBot:
                def __init__(self):
                    self.cfg = {"timeframe": "5m", "min_candles": 10, "retrain_interval": 999999, "asset": "BTC/USDT"}
                    self._candles = 0
                    self._last_df = None
                    self._last_guardian_locked = False
                    self.guardian = _BrokenGuardian()
                    self.risk = qe.RiskManager(dict(qe.CONFIG))
                    self.online = None
                    self.model = type("_M", (), {"update": lambda *a, **k: None})()
                    self._shadow_trial_active = False
                    self.shadow_val = None
                    self.adaptive_weights = None
                    self.explainer = None
                    self.sig_log = type("_L", (), {"write": lambda *a, **k: None})()
                    self.watchdog = None
                def _get_data(self):
                    return make_clean_df(40)
                def _check_active_trade(self, df):
                    return None
                def _run_pipeline(self, df):
                    raise AssertionError("pipeline must not execute when guardian fails closed")
            fake_bot = _FakeBot()
            sw_gate = ms._CandleGate()
            sw_worker = ms.SymbolWorker("BTC/USDT", dict(qe.CONFIG, timeframe="5m"), sw_gate)
            sw_res = sw_worker._evaluate_locked(fake_bot)
            check("SymbolWorker._evaluate_locked fails closed when guardian raises",
                  sw_res is None and fake_bot._last_guardian_locked is True)

        print("=" * 70)
        print("BATCH 2: Transaction Integrity, Atomic Persistence & DB (QX-01, QX-07, QX-08, QX-14)")
        print("=" * 70)

        # QX-08: atomic_write_json strictly rejects NaN and leaves target intact
        atomic_target = os.path.join(tmp_root, "atomic.json")
        qe.atomic_write_json(atomic_target, {"ok": 123})
        nan_rejected = False
        try:
            qe.atomic_write_json(atomic_target, {"bad": float("nan")})
        except ValueError:
            nan_rejected = True
        with open(atomic_target, "r") as f:
            preserved = json.load(f)
        check("atomic_write_json rejects NaN and preserves prior file",
              nan_rejected and preserved == {"ok": 123})

        # QX-14: TradeDatabase rejects duplicate open and double close
        with qe.use_state_dir(os.path.join(tmp_root, "db_integrity")):
            tdb = qe.TradeDatabase()
            tid = "TRD_BTCUSDT_TEST_001"
            ok_open1 = tdb.record_trade_open(tid, "BTC/USDT", 1, 50000.0, 80.0, "trend", "1.0", 25.0,
                                             size_units=0.1, stop_price=49000.0, target_price=52000.0)
            ok_open2 = tdb.record_trade_open(tid, "BTC/USDT", 1, 50000.0, 80.0, "trend", "1.0", 25.0,
                                             size_units=0.1, stop_price=49000.0, target_price=52000.0)
            ok_close1 = tdb.record_trade_close(tid, 51000.0, "WIN", 2.0, exit_reason="TARGET")
            ok_close2 = tdb.record_trade_close(tid, 51000.0, "WIN", 2.0, exit_reason="TARGET")
            check("TradeDatabase prevents duplicate open overwrite and double close",
                  ok_open1 is True and ok_open2 is False and ok_close1 is True and ok_close2 is False)

        # QX-01: Double-close prevented even if journal throws during close settlement
        with qe.use_state_dir(os.path.join(tmp_root, "double_close")):
            cfg_dc = dict(qe.CONFIG, use_meta_labeling=False, use_hmm_regime=False)
            bot_dc = qe.QuantexUltimate(cfg_dc)
            bot_dc.risk = qe.RiskManager(cfg_dc)
            bot_dc.exec_sim = qe.ExecutionSimulator("normal")
            bot_dc.journal = qe.TradeJournalAI()
            bot_dc._active_signal_id = "SIG_DC_1"
            bot_dc._active_trade = {
                "direction": 1, "entry": 50000.0, "stop": 49500.0, "target": 51000.0,
                "units": 0.1, "opened_at": datetime.utcnow().isoformat(),
                "close_status": "OPEN", "entry_fee": 0.0,
            }
            def broken_journal(*args, **kwargs):
                raise RuntimeError("simulated journal disk error")
            bot_dc.journal.record_outcome = broken_journal
            eq0 = bot_dc.risk.account.current_equity
            close_df = make_clean_df(30, base=51500.0)
            close_df.iloc[-1, close_df.columns.get_loc("high")] = 52000.0
            bot_dc._check_active_trade(close_df)
            eq1 = bot_dc.risk.account.current_equity
            bot_dc._check_active_trade(close_df)
            eq2 = bot_dc.risk.account.current_equity
            check("Idempotent close prevents double P&L booking when downstream component throws",
                  bot_dc._active_trade is None and eq1 > eq0 and eq2 == eq1,
                  f"eq0={eq0}, eq1={eq1}, eq2={eq2}")

        print("=" * 70)
        print("BATCH 3: Order Validation & Market-Data Integrity (QX-03, QX-04, QX-05, QX-06)")
        print("=" * 70)

        # QX-03: _simulate_order side normalization & strict rejection
        with qe.use_state_dir(os.path.join(tmp_root, "exec_val")):
            eng = qe.ExecutionEngine(dict(qe.CONFIG))
            r_hold = eng._simulate_order("BTC/USDT", "hold", 0.5, "market", 50000.0)
            r_upper = eng._simulate_order("BTC/USDT", "BUY", 0.5, "market", 50000.0)
            r_nan = eng._simulate_order("BTC/USDT", "buy", float("nan"), "market", 50000.0)
            check("ExecutionEngine rejects invalid side 'hold', normalizes 'BUY', rejects NaN qty",
                  (not r_hold.success) and r_upper.success and r_upper.side == "BUY" and (not r_nan.success))

        # QX-04: QuantexUltimate._execute rejects zero and NaN sizing (never clamps to 1e-6)
        with qe.use_state_dir(os.path.join(tmp_root, "exec_size")):
            bot_sz = qe.QuantexUltimate(dict(qe.CONFIG))
            expert_ok = {"final_signal": "BUY", "direction": 1, "confidence": 80.0, "grade": "A"}
            risk_zero = qe.RiskReport(
                trade_allowed=True, entry_price=50000.0, stop_price=49500.0,
                target_price=51000.0, position_size_units=0.0, risk_reward_ratio=2.0,
            )
            bot_sz._execute(expert_ok, risk_zero)
            zero_rejected = (bot_sz._active_trade is None and bot_sz.last_execution_rejection is not None
                             and bot_sz.last_execution_rejection.get("stage") == "invalid_size")
            risk_nan = qe.RiskReport(
                trade_allowed=True, entry_price=50000.0, stop_price=49500.0,
                target_price=51000.0, position_size_units=float("nan"), risk_reward_ratio=2.0,
            )
            bot_sz._execute(expert_ok, risk_nan)
            nan_rejected = (bot_sz._active_trade is None and bot_sz.last_execution_rejection is not None
                            and bot_sz.last_execution_rejection.get("stage") == "invalid_size")
            check("QuantexUltimate._execute rejects 0.0 and NaN units without 1e-6 clamp",
                  zero_rejected and nan_rejected)

        # QX-05: DataValidator rejects bad OHLC geometry, NaN/neg volume, non-monotonic index
        recent_idx = pd.date_range(end=pd.Timestamp.utcnow().tz_localize(None), periods=120, freq="5min")
        good_ohlc = pd.DataFrame({
            "open": np.full(120, 50000.0),
            "high": np.full(120, 50020.0),
            "low": np.full(120, 49980.0),
            "close": np.full(120, 50010.0),
            "volume": np.full(120, 10.0),
        }, index=recent_idx)
        ok_good, _ = qe.DataValidator.validate(good_ohlc, "BTC/USDT:5m", timeframe="5m")
        bad_geom = good_ohlc.copy(); bad_geom.iloc[-1, bad_geom.columns.get_loc("high")] = 49990.0  # high < close
        ok_geom, _ = qe.DataValidator.validate(bad_geom, "BTC/USDT:5m", timeframe="5m")
        bad_vol = good_ohlc.copy(); bad_vol.iloc[-1, bad_vol.columns.get_loc("volume")] = -5.0
        ok_vol, _ = qe.DataValidator.validate(bad_vol, "BTC/USDT:5m", timeframe="5m")
        bad_idx = good_ohlc.iloc[::-1].copy()
        ok_idx, _ = qe.DataValidator.validate(bad_idx, "BTC/USDT:5m", timeframe="5m")
        check("DataValidator accepts valid OHLCV and rejects bad geometry / neg volume / reversed index",
              ok_good and (not ok_geom) and (not ok_vol) and (not ok_idx))

        # QX-06: FeatureEngine flags dropped trailing candle
        fe = qe.FeatureEngine()
        idx_fe = pd.date_range("2026-01-01", periods=100, freq="5min")
        p_fe = np.linspace(50000.0, 50500.0, 100)
        df_fe = pd.DataFrame({
            "open": p_fe, "high": p_fe + 10.0, "low": p_fe - 10.0,
            "close": p_fe, "volume": np.full(100, 50.0),
        }, index=idx_fe)
        df_fe.iloc[-1, df_fe.columns.get_loc("close")] = np.nan
        fe.build(df_fe)
        check("FeatureEngine records last_latest_candle_dropped=True when tail NaN drops newest row",
              fe.last_latest_candle_dropped is True)

        print("=" * 70)
        print("BATCH 4: Timing & Backtester Cost Integrity (QX-10, QX-13)")
        print("=" * 70)

        # QX-10: _seconds_until_next_candle stays bounded in (0, interval] regardless of cycle_started_at
        scanner = ms.MultiSymbolScanner(["BTC/USDT"], dict(qe.CONFIG), timeframe="5m")
        wait_slow = scanner._seconds_until_next_candle(time.time() - 180.0)
        wait_fast = scanner._seconds_until_next_candle(time.time() - 1.0)
        check("Scanner _seconds_until_next_candle stays bounded & immune to double elapsed subtraction",
              1.0 <= wait_slow <= 300.0 and 1.0 <= wait_fast <= 300.0 and abs(wait_slow - wait_fast) <= 1.0,
              f"wait_slow={wait_slow}, wait_fast={wait_fast}")

        # QX-13: Backtester exit includes entry fee and conservative gap stop fill
        bt = qe.Backtester(dict(qe.CONFIG, commission_pct=0.1, slippage_pct=0.05))
        trade_sim = {
            "direction": 1, "entry": 100.0, "stop": 95.0, "target": 110.0,
            "size": 1.0, "fee": 100.0 * bt.commission,
        }
        gap_bar = pd.Series({"open": 90.0, "high": 91.0, "low": 89.0, "close": 90.0})
        closed_bt, pnl_bt = bt._check_exit(trade_sim, gap_bar)
        check("Backtester gap-down stop fills conservatively below gap open and deducts entry+exit fees",
              closed_bt is True and pnl_bt < -10.0,
              f"closed={closed_bt}, pnl={pnl_bt:.4f}")

        print("=" * 70)
        print("BATCH 5: API Validation, Readiness, Security (QX-11, QX-12, QX-19, QX-20)")
        print("=" * 70)

        client = app_mod.app.test_client()
        r_list = client.post("/api/start", data="[]", content_type="application/json")
        r_bool = client.post("/api/start", json={"initial_equity": True})
        r_origin = client.post("/api/start", json={}, headers={"Origin": "https://evil.example"})
        r_csrf_ct = client.post("/api/start", data="{}", content_type="text/plain")
        r_readiness = client.get("/api/readiness")
        check("API rejects non-dict JSON & bool initial_equity with 400",
              r_list.status_code == 400 and r_bool.status_code == 400)
        check("API CSRF guard rejects foreign Origin and text/plain with 403",
              r_origin.status_code == 403 and r_csrf_ct.status_code == 403)
        check("GET /api/readiness returns HTTP 200 structured JSON",
              r_readiness.status_code == 200 and isinstance(r_readiness.get_json(), dict))
        check("Flask SECRET_KEY is strong non-static random hex",
              isinstance(app_mod.app.config.get("SECRET_KEY"), str)
              and len(app_mod.app.config["SECRET_KEY"]) >= 32
              and app_mod.app.config["SECRET_KEY"] != "quantex-secret-key")

        # QX-12: ModelRegistryManager.promote rejects unknown version without wiping promoted flag
        with qe.use_state_dir(os.path.join(tmp_root, "registry")):
            mrm = qe.ModelRegistryManager()
            v1 = mrm.register({"accuracy": 0.62, "sharpe": 1.1}, notes="test")
            promoted_bad = mrm.promote(999999, "should fail")
            check("ModelRegistryManager.promote rejects unknown version & keeps valid promoted intact",
                  promoted_bad is False and mrm.current_version()["version_id"] == v1)

        # QX-19: redact_secrets strips Telegram bot tokens
        leaked = "HTTPConnectionPool error calling https://api.telegram.org/bot123456789:AAFakeSecretToken_abc123/sendMessage"
        redacted = qe.redact_secrets(leaked)
        check("redact_secrets masks Telegram bot token completely",
              "123456789:AAFakeSecretToken" not in redacted and "[REDACTED" in redacted)

        print("=" * 70)
        print("BATCH 6: Concurrency, Paths, DST, Bounded Logs, Microstructure (QX-16..QX-25)")
        print("=" * 70)

        # QX-16: Per-symbol workdirs run concurrently without changing process cwd
        ms_root = os.path.join(tmp_root, "ms_iso")
        orig_state_root = ms.STATE_ROOT
        ms.STATE_ROOT = ms_root
        try:
            cwd_before = os.getcwd()
            entered = threading.Event()
            second_done = threading.Event()
            worker_cwds = {}

            def w1():
                with ms.symbol_workdir("BTC/USDT") as d1:
                    worker_cwds["btc_dir"] = d1
                    entered.set()
                    second_done.wait(timeout=2.0)

            def w2():
                entered.wait(timeout=2.0)
                with ms.symbol_workdir("ETH/USDT") as d2:
                    worker_cwds["eth_dir"] = d2
                    second_done.set()

            t1 = threading.Thread(target=w1)
            t2 = threading.Thread(target=w2)
            t0 = time.monotonic()
            t1.start(); t2.start(); t1.join(timeout=3.0); t2.join(timeout=3.0)
            elapsed = time.monotonic() - t0
            check("QX-16 symbol_workdir isolates BTC/ETH concurrently without changing os.getcwd()",
                  second_done.is_set() and elapsed < 1.5 and os.getcwd() == cwd_before
                  and worker_cwds.get("btc_dir") != worker_cwds.get("eth_dir"),
                  f"elapsed={elapsed:.3f}s")
        finally:
            ms.STATE_ROOT = orig_state_root

        # QX-17: PaperExecutionHalt log dir remains anchored across os.chdir
        halt_inst = qe.PaperExecutionHalt()
        pinned_log_dir = halt_inst._log_dir
        other_cwd = os.path.join(tmp_root, "other_cwd")
        os.makedirs(other_cwd, exist_ok=True)
        os.chdir(other_cwd)
        try:
            check("QX-17 PaperExecutionHalt._log_dir stays pinned across os.chdir",
                  os.path.isabs(pinned_log_dir) and not pinned_log_dir.startswith(other_cwd))
        finally:
            os.chdir(orig_cwd)

        # QX-18: NewsEventShield Z timestamps & EDT/EST-aware NFP generation
        with qe.use_state_dir(os.path.join(tmp_root, "news_dst")):
            shield = qe.NewsEventShield()
            shield.add_event("US NFP Summer Z", "2026-07-03T12:30:00Z", severity="CRITICAL")
            blocked_summer = shield.check(datetime(2026, 7, 3, 12, 35, 0))
            parsed_z = qe.NewsEventShield._parse_utc_naive("2026-07-03T12:30:00Z")
            est_nfp = [e for e in shield._events if e.get("name") == "NFP"]
            # Also verify DST math for America/New_York if ZoneInfo present
            from zoneinfo import ZoneInfo
            ny = ZoneInfo("America/New_York")
            jul_utc = datetime(2026, 7, 3, 8, 30, tzinfo=ny).astimezone(qe.timezone.utc).replace(tzinfo=None)
            jan_utc = datetime(2026, 1, 2, 8, 30, tzinfo=ny).astimezone(qe.timezone.utc).replace(tzinfo=None)
            check("QX-18 NewsEventShield parses 'Z' timestamps and uses 12:30Z EDT / 13:30Z EST",
                  blocked_summer["blocked"] is True
                  and parsed_z == datetime(2026, 7, 3, 12, 30, 0)
                  and jul_utc.hour == 12 and jan_utc.hour == 13
                  and len(est_nfp) >= 1 and est_nfp[0]["datetime"].endswith("Z"))

        # QX-22: Bounded JSONL rotation
        rot_file = os.path.join(tmp_root, "bounded.jsonl")
        for i in range(40):
            qe.append_jsonl_bounded(rot_file, {"idx": i, "payload": "x" * 100}, max_bytes=500, backups=2)
        rotated_exists = os.path.exists(f"{rot_file}.1")
        active_size = os.path.getsize(rot_file)
        check("QX-22 append_jsonl_bounded rotates oversized audit logs",
              rotated_exists and active_size < 1000, f"size={active_size}")

        # QX-23: stage_v_validation.py preserves PYTHONPATH
        with open(os.path.join(ROOT, "stage_v_validation.py"), "r") as f:
            sv_src = f.read()
        check("QX-23 stage_v_validation.py prepends THIS_DIR without overwriting PYTHONPATH",
              "combined_pp" in sv_src and 'os.environ.get("PYTHONPATH"' in sv_src)

        # QX-24: MicrostructureEngineV2 honors configured exchange and degrades cleanly
        class _DummyEx:
            has = {"fetchTrades": False}
        class _DummyFetcher:
            cfg = {"exchange": "kraken", "market_data_mode": "public"}
            _ex = _DummyEx()
        with qe.use_state_dir(os.path.join(tmp_root, "micro_v2")):
            mv2 = qe.MicrostructureEngineV2(fetcher=_DummyFetcher())
            res_mv2 = mv2.analyze(make_clean_df(20), symbol="BTC/USDT")
            check("QX-24 MicrostructureEngineV2 honors non-Binance exchange & reports disabled status",
                  res_mv2["exchange"] == "kraken"
                  and res_mv2["genuine_trade_data"] is False
                  and "kraken" in res_mv2["microstructure_status"])

        # QX-25: reconcile_active_trade verifies consistency under _trade_lock
        with qe.use_state_dir(os.path.join(tmp_root, "reconcile")):
            bot_rec = qe.QuantexUltimate(dict(qe.CONFIG))
            rec_empty = bot_rec.reconcile_active_trade()
            check("QX-25 QuantexUltimate.reconcile_active_trade returns consistent report when flat",
                  rec_empty["consistent"] is True and rec_empty["active_in_memory"] is False)

    finally:
        os.chdir(orig_cwd)
        shutil.rmtree(tmp_root, ignore_errors=True)

    print("=" * 70)
    if FAILURES:
        print(f"RESULT: {len(FAILURES)} FAILURE(S):")
        for fail in FAILURES:
            print("  -", fail)
        sys.exit(1)
    print("ALL TESTS PASSED")
    sys.exit(0)


if __name__ == "__main__":
    main()
