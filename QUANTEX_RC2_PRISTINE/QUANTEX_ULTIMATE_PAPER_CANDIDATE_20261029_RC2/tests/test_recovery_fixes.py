"""
test_recovery_fixes.py
======================================================================
Regression tests for the controlled-recovery fixes (see RELEASE_NOTES.md):

  B1  process_candle() consumed the still-forming newest candle
  B2  model-registry metadata reported len(FEATURE_COLS) instead of the
      number of features actually fitted
  B3  setup_check.py accepted Python >= 3.10 (release needs 64-bit 3.12.x)
  B4  /api/stop: a worker blocked in a DataFetcher retry back-off could not
      be woken, and a stop() that timed out never completed shutdown
  B5  tests/test_public_paper_mode.py failed when run directly
  B6  stage_v_validation.py --strict must not let a skipped lint pass

Usage: python tests/test_recovery_fixes.py   (exit 0 = all pass)
"""
import ast
import os
import subprocess
import sys
import tempfile
import threading
import time
import types
from datetime import datetime, timedelta, timezone

import pandas as pd

_THIS = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_THIS)
sys.path.insert(0, _ROOT)
_SCRATCH = tempfile.mkdtemp(prefix="qtx_rec_")
os.chdir(_SCRATCH)

import quantex_engine as qe  # noqa: E402

FAILURES = []


def check(name, ok):
    print(f"[{'PASS' if ok else 'FAIL'}] {name}")
    if not ok:
        FAILURES.append(name)


# ── B1: process_candle uses closed candles only ─────────────────────────
print("=" * 70); print("B1 -- process_candle() drops the forming candle"); print("=" * 70)


class _Stop(Exception):
    pass


def _frame(last_open_age_sec, n=50, step=300):
    now = datetime.now(timezone.utc)
    last = pd.Timestamp(now - timedelta(seconds=last_open_age_sec))
    idx = pd.DatetimeIndex([last - pd.Timedelta(seconds=step * (n - 1 - i)) for i in range(n)])
    return pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1.0}, index=idx)


def _run_process_candle(df):
    seen = {}
    bot = qe.QuantexUltimate.__new__(qe.QuantexUltimate)
    bot._candles = 0
    bot.cfg = {"timeframe": "5m"}
    bot.fetcher = types.SimpleNamespace(
        _drop_forming_mtf_candle=lambda d, tf: qe.DataFetcher._drop_forming_mtf_candle(None, d, tf))
    bot._get_data = lambda *a, **k: df

    def _capture(d):
        seen["df"] = d
        raise _Stop
    bot._check_active_trade = _capture
    try:
        bot.process_candle()
    except _Stop:
        pass
    return seen.get("df")


forming = _frame(last_open_age_sec=60)        # opened 1 min ago -> 5m candle still forming
got = _run_process_candle(forming)
check("forming newest candle is removed before any processing",
      got is not None and len(got) == len(forming) - 1 and got.index[-1] == forming.index[-2])
closed = _frame(last_open_age_sec=300 + 30)   # opened 5.5 min ago -> closed
got2 = _run_process_candle(closed)
check("a closed newest candle is kept", got2 is not None and len(got2) == len(closed))
src = ast.get_source_segment(open(os.path.join(_ROOT, "quantex_engine.py"), encoding="utf-8").read(),
                             [n for n in ast.walk(ast.parse(open(os.path.join(_ROOT, "quantex_engine.py"),
                              encoding="utf-8").read())) if isinstance(n, ast.FunctionDef)
                              and n.name == "process_candle"][0])
check("process_candle source calls _get_closed_data() and never _get_data()",
      "_get_closed_data()" in src and "self._get_data()" not in src)

# ── B2: registry metadata ───────────────────────────────────────────────
print("=" * 70); print("B2 -- registry n_features = fitted features"); print("=" * 70)
eng = ast.parse(open(os.path.join(_ROOT, "quantex_engine.py"), encoding="utf-8").read())
found = None
for n in ast.walk(eng):
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "register":
        for kw in n.keywords:
            if kw.arg == "metrics" and isinstance(kw.value, ast.Dict):
                d = {k.value: v for k, v in zip(kw.value.keys, kw.value.values) if isinstance(k, ast.Constant)}
                if "n_features" in d:
                    found = d
check("startup registry call records n_features", found is not None)
if found:
    txt = ast.unparse(found["n_features"])
    check(f"n_features is len(<model>.fitted_features), not len(FEATURE_COLS)  [{txt}]",
          "fitted_features" in txt and "FEATURE_COLS" not in txt)
    check("candidate pool size is recorded separately as n_candidate_features",
          "n_candidate_features" in found and "FEATURE_COLS" in ast.unparse(found["n_candidate_features"]))

# ── B3: setup_check gate ────────────────────────────────────────────────
print("=" * 70); print("B3 -- setup_check.py demands 64-bit Python 3.12"); print("=" * 70)
import io, contextlib  # noqa: E402
import setup_check  # noqa: E402


def _gate(vi, maxsize):
    real_vi, real_ms = sys.version_info, sys.maxsize
    try:
        sys.version_info = types.SimpleNamespace(major=vi[0], minor=vi[1], micro=vi[2],
                                                 __getitem__=None)

        class VI(tuple):
            major = property(lambda s: s[0])
            minor = property(lambda s: s[1])
            micro = property(lambda s: s[2])
        sys.version_info = VI(vi)
        sys.maxsize = maxsize
        with contextlib.redirect_stdout(io.StringIO()):
            return setup_check.check_python_version()
    finally:
        sys.version_info, sys.maxsize = real_vi, real_ms


check("Python 3.12.0 64-bit accepted", _gate((3, 12, 0), 2 ** 63 - 1) is True)
check("Python 3.12.3 64-bit accepted", _gate((3, 12, 3), 2 ** 63 - 1) is True)
check("Python 3.13.6 rejected", _gate((3, 13, 6), 2 ** 63 - 1) is False)
check("Python 3.11 rejected", _gate((3, 11, 9), 2 ** 63 - 1) is False)
check("32-bit Python 3.12 rejected", _gate((3, 12, 0), 2 ** 31 - 1) is False)

# ── B4: shutdown ────────────────────────────────────────────────────────
print("=" * 70); print("B4 -- stop() wakes blocked retries and always finalizes"); print("=" * 70)
cfg = dict(qe.CONFIG)
cfg.update({"dry_run": True, "max_retries": 3, "retry_delay_sec": 30})
f = qe.DataFetcher(cfg)
calls = {"n": 0}


def _boom(*a, **k):
    calls["n"] += 1
    raise RuntimeError("simulated network failure")


f._raw_fetch = _boom
res = {}
qe.SHUTDOWN_EVENT.clear()


def _worker():
    t0 = time.time()
    res["out"] = f.fetch("BTC/USDT", "5m", 10)
    res["secs"] = time.time() - t0


th = threading.Thread(target=_worker, daemon=True)
th.start()
time.sleep(0.4)
check("fetch is blocked in its 30 s retry back-off (1 attempt made so far)", th.is_alive() and calls["n"] == 1)
qe.SHUTDOWN_EVENT.set()
th.join(timeout=5)
check("setting SHUTDOWN_EVENT wakes it within seconds (not 90 s)", (not th.is_alive()) and res.get("secs", 99) < 5)
check("fetch returned None and made NO further attempts after shutdown", res.get("out") is None and calls["n"] == 1)
qe.SHUTDOWN_EVENT.clear()

# per-attempt delay semantics unchanged when no shutdown is requested
f2 = qe.DataFetcher({**cfg, "max_retries": 2, "retry_delay_sec": 0.05})
f2._raw_fetch = _boom
t0 = time.time()
f2.fetch("BTC/USDT", "5m", 10)
check("without shutdown the per-attempt retry delay is still honored (>= 0.09 s)", time.time() - t0 >= 0.09)

import multi_symbol as ms  # noqa: E402


class _FakeWorker:
    def __init__(self): self.shutdowns = 0
    def shutdown(self): self.shutdowns += 1


class _FakeDB:
    def __init__(self): self.backups = 0
    def backup_rotate(self, max_backups=5): self.backups += 1


def _scanner():
    sc = ms.MultiSymbolScanner.__new__(ms.MultiSymbolScanner)
    sc._stop_flag = threading.Event()
    sc._thread = None
    sc._scanner_status = "idle"
    sc._finalize_lock = threading.Lock()
    sc._finalized = False
    sc._lifecycle_lock = threading.RLock()   # RC2 per-session lifecycle state
    sc._session = 0
    sc.last_error = None
    sc.workers = {"A": _FakeWorker(), "B": _FakeWorker()}
    sc.trade_db = _FakeDB()
    sc.events = []
    sc._emit = lambda e: sc.events.append(e)
    return sc


# (a) startup blocked longer than stop()'s join timeout, released afterwards
sc = _scanner()
release = threading.Event()
sc._startup_all_workers = lambda: release.wait(15)     # simulates a blocking network call / training
sc.start()
time.sleep(0.2)
returned = sc.stop(join_timeout=0.3)
check("stop() reports NOT fully stopped while the thread is blocked", returned is False and sc._scanner_status == "stopping")
check("no shutdown has run yet (workers untouched while blocked)",
      all(w.shutdowns == 0 for w in sc.workers.values()) and sc.trade_db.backups == 0)
release.set()
sc._thread.join(timeout=5)
check("after the blocked call returns the thread exits", not sc._thread.is_alive())
check("shutdown COMPLETED AUTOMATICALLY: every worker shut down exactly once",
      all(w.shutdowns == 1 for w in sc.workers.values()))
check("state backup ran exactly once", sc.trade_db.backups == 1)
check("scanner_status is 'stopped'", sc._scanner_status == "stopped")
check("a scanner_stopped event was emitted", any(e.get("type") == "scanner_stopped" for e in sc.events))
check("SHUTDOWN_EVENT was cleared so later fetchers are unaffected", not qe.SHUTDOWN_EVENT.is_set())
sc._finalize_stop_once()
check("a second finalize is a no-op (still exactly once)",
      all(w.shutdowns == 1 for w in sc.workers.values()) and sc.trade_db.backups == 1)

# (b) normal stop: thread finishes inside the join window
sc2 = _scanner()
sc2._startup_all_workers = lambda: None
sc2._run_one_cycle = lambda: None
sc2._periodic_maintenance = lambda: None
sc2._seconds_until_next_candle = lambda t: 30
sc2.start()
time.sleep(0.3)
ok = sc2.stop(join_timeout=5)
check("normal stop() returns fully stopped", ok is True and sc2._scanner_status == "stopped")
check("normal stop: each worker shut down exactly once, one backup",
      all(w.shutdowns == 1 for w in sc2.workers.values()) and sc2.trade_db.backups == 1)

# ── B5: direct execution of test_public_paper_mode.py ───────────────────
print("=" * 70); print("B5 -- tests/test_public_paper_mode.py runs directly"); print("=" * 70)
r = subprocess.run([sys.executable, os.path.join(_THIS, "test_public_paper_mode.py")],
                   capture_output=True, text=True, timeout=120, cwd=_SCRATCH)
check("direct run exits 0 (was ModuleNotFoundError)", r.returncode == 0)

# ── B6: harness --strict ────────────────────────────────────────────────
print("=" * 70); print("B6 -- harness strict mode exists"); print("=" * 70)
h = open(os.path.join(_ROOT, "stage_v_validation.py"), encoding="utf-8").read()
check("stage_v_validation.py defines --strict and downgrades skipped checks to FAIL",
      '"--strict"' in h and "STRICT MODE" in h and 'report["overall_status"] = "FAIL"' in h)
dev = open(os.path.join(_ROOT, "requirements-dev.txt"), encoding="utf-8").read()
check("requirements-dev.txt pins pyflakes (required by --strict)", "pyflakes==" in dev)

print("=" * 70)
if FAILURES:
    print(f"RESULT: {len(FAILURES)} FAILURE(S):")
    for x in FAILURES:
        print("  -", x)
    sys.exit(1)
print("ALL TESTS PASSED")
sys.exit(0)
