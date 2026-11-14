"""
test_rc2_halt_and_lifecycle.py
======================================================================
RC2 regression tests for

  F-06  ExecutionEngine.emergency_kill() was not an application-wide halt:
        the strategy path (BrokerAdapter) ignored it
  F-05  an unexpected scanner startup/loop failure skipped cleanup, and
        several start/stop sequences could mis-report status or let a stale
        session's cleanup touch a newer one

Evidence class: A (unit / fixture tests with real scanner + real halt code,
fake workers). Every exchange object is a recording spy (zero calls asserted).

Usage: python tests/test_rc2_halt_and_lifecycle.py   (exit 0 = all pass)
"""
import json
import os
import sys
import tempfile
import threading
import time
import types

_THIS = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_THIS)
sys.path.insert(0, _ROOT)
_SCRATCH = tempfile.mkdtemp(prefix="qtx_rc2halt_")
os.chdir(_SCRATCH)

import quantex_engine as qe  # noqa: E402
import multi_symbol as ms  # noqa: E402

FAILURES = []


def check(name, ok):
    print(f"[{'PASS' if ok else 'FAIL'}] {name}")
    if not ok:
        FAILURES.append(name)


class Spy:
    """Any attribute call is recorded; returns an order-shaped dict."""
    def __init__(self):
        object.__setattr__(self, "calls", [])

    def __getattr__(self, n):
        if n.startswith("__"):
            raise AttributeError(n)

        def f(*a, **k):
            self.calls.append(n)
            return {"id": "S", "filled": 1, "average": 1.0}
        return f


def cfg():
    return {**qe.CONFIG, "dry_run": True}


def fills_allowed():
    """Does EVERY supported fill route currently accept a simulated fill?
    Returns {route: bool} for ExecutionEngine.place_order, place_bracket,
    BrokerAdapter paper fill (strategy route)."""
    e = qe.ExecutionEngine(cfg())
    b = qe.BrokerAdapter("paper")
    return {"engine.place_order": bool(e.place_order("BTC/USDT", "buy", 0.01, "market", 100.0).success),
            "engine.place_bracket": bool(e.place_bracket("BTC/USDT", "buy", 0.01, 100.0, 95.0, 110.0).get("success")),
            "broker.place_order": bool(b.place_order("BTC/USDT", "buy", 0.01, 100.0, 95.0, 110.0).get("success"))}


def strategy_route_fills():
    """The real QuantexUltimate._execute route (strategy -> simulator -> broker)."""
    import pandas as pd
    from datetime import datetime, timezone, timedelta

    class C:
        def __init__(self): self.calls = []
        def __getattr__(self, n):
            if n.startswith("__"): raise AttributeError(n)
            return lambda *a, **k: self.calls.append(n)

    class M(C):
        def record_signal(self, *a, **k): self.calls.append("rs"); return "SIG"
    b = qe.QuantexUltimate.__new__(qe.QuantexUltimate)
    b.cfg = {**qe.CONFIG, "asset": "BTC/USDT", "timeframe": "5m", "simulate_entry_delay": False}
    b._active_trade = None; b._active_signal_id = None; b._last_alert = None
    b.bayes_sizer = b.session_analyzer = b.model = b.model_registry = b.alerts = b.fetcher = None
    b.exec_sim = qe.ExecutionSimulator("normal"); b.broker = qe.BrokerAdapter("paper"); b.executor = C()
    ts = pd.Timestamp(datetime.now(timezone.utc) - timedelta(minutes=5))
    b._last_df = pd.DataFrame({"close": [100.0], "atr_pct": [0.002], "atr_ratio": [1.0]}, index=[ts])
    b.meta_labeler = M(); b.port_guardian = C(); b.risk = C(); b.journal = C(); b.trade_db = C()
    b._persist_active_trade = lambda: None
    r = types.SimpleNamespace(trade_allowed=True, entry_price=100.0, stop_price=95.0, target_price=110.0,
                              position_size_units=1.0, risk_reward_ratio=2.0, risk_score=0.1)
    b._execute({"final_signal": "BUY", "risk_multiplier": 1.0, "exec_size_factor": 1.0, "confidence": 70.0,
                "direction": 1, "ensemble_prob": 0.6, "regime": "x"}, r)
    return b


# ══ F-06 -- one authoritative halt, every route ═════════════════════════
print("=" * 70); print("F-06 -- shared halt: every activation entry point stops EVERY fill route"); print("=" * 70)
check("baseline: with no halt every fill route accepts a simulated fill", all(fills_allowed().values()))
check("baseline: the strategy route (_execute) fills", strategy_route_fills()._active_trade is not None)

spy = Spy()
flask_client = None


def activate_via(entry):
    if entry == "ExecutionEngine.emergency_kill":
        qe.ExecutionEngine(cfg()).emergency_kill("test via engine")
    elif entry == "BrokerAdapter.emergency_kill":
        qe.BrokerAdapter("paper").emergency_kill("test via broker")
    elif entry == "MultiSymbolScanner.emergency_halt":
        ms.MultiSymbolScanner.emergency_halt(ms.MultiSymbolScanner.__new__(ms.MultiSymbolScanner), "test via scanner")
    elif entry == "POST /api/halt":
        r = flask_client.post("/api/halt", json={"reason": "test via api"})
        assert r.status_code == 200, r.status_code
    elif entry == "PaperExecutionHalt.activate":
        qe.PAPER_HALT.activate("test", "test direct")


os.environ.pop("QUANTEX_API_TOKEN", None)
os.environ.pop("QUANTEX_ALLOW_LIVE_TRADING", None)
sys.modules.pop("app", None)
import app as _app  # noqa: E402
flask_client = _app.app.test_client()

for entry in ("ExecutionEngine.emergency_kill", "BrokerAdapter.emergency_kill", "MultiSymbolScanner.emergency_halt",
              "POST /api/halt", "PaperExecutionHalt.activate"):
    activate_via(entry)
    st = qe.PAPER_HALT.status()
    check(f"[{entry}] halt is active and reports a source and reason",
          qe.PAPER_HALT.halted and st["halted"] and st["source"] and st["reason"].startswith("test"))
    res = fills_allowed()
    check(f"[{entry}] engine.place_order / engine.place_bracket / broker fill ALL refused: {res}", not any(res.values()))
    b = strategy_route_fills()
    check(f"[{entry}] the strategy route (_execute) fills nothing and records stage='halted'",
          b._active_trade is None and len(b.broker._fills) == 0
          and b.last_execution_rejection and b.last_execution_rejection["stage"] == "halted"
          and len(b.meta_labeler.calls) == 0 and len(b.trade_db.calls) == 0)
    msg = qe.ExecutionEngine(cfg()).place_order("BTC/USDT", "buy", 1, "market", 1.0).error
    check(f"[{entry}] refusal text names the kill switch and is not reported as a fill", "KILL SWITCH" in str(msg))
    qe.PAPER_HALT.release("test", f"cleanup after {entry}")
    check(f"[{entry}] after an explicit release every route accepts fills again", all(fills_allowed().values()))

# ---- release must be explicit and auditable
qe.PAPER_HALT.activate("test", "audit check")
for bad in ("", "   ", None):
    try:
        qe.PAPER_HALT.release("test", bad)
        check(f"release with reason {bad!r} is refused", False)
    except ValueError:
        check(f"release with reason {bad!r} is refused", True)
check("a refused release leaves the halt ACTIVE", qe.PAPER_HALT.halted)
r = flask_client.post("/api/halt/release", json={})
check("POST /api/halt/release without a reason -> 400 and still halted", r.status_code == 400 and qe.PAPER_HALT.halted)
check("GET /api/halt exposes the state", flask_client.get("/api/halt").get_json()["halted"] is True)
check("GET /api/status (no scanner started) also exposes the halt",
      flask_client.get("/api/status").get_json().get("execution_halt", {}).get("halted") is True)
r = flask_client.post("/api/halt/release", json={"reason": "operator reviewed the incident"})
check("POST /api/halt/release with a reason -> released", r.status_code == 200 and not qe.PAPER_HALT.halted)
hist = qe.PAPER_HALT.status()["history"]
check("history records halts and releases with source, reason and timestamp",
      any(h["action"] == "halt" for h in hist) and any(h["action"] == "release" and h["reason"] == "operator reviewed the incident" for h in hist)
      and all(h["ts"] and h["source"] for h in hist))
lines = [json.loads(x) for x in open(os.path.join("logs", "execution_halt.jsonl"), encoding="utf-8")]
check("every transition is appended to logs/execution_halt.jsonl", {"halt", "release"} <= {x["action"] for x in lines})
qe.PAPER_HALT.activate("test", "idempotent")
qe.PAPER_HALT.activate("test", "idempotent again")
check("activating twice is harmless (recorded as halt_repeat)", any(h["action"] == "halt_repeat" for h in qe.PAPER_HALT.status()["history"]))
qe.PAPER_HALT.release("test", "cleanup")

# ---- security: auth applies when a token is configured
os.environ["QUANTEX_API_TOKEN"] = "rc2-token"
sys.modules.pop("app", None)
import app as _app2  # noqa: E402
c2 = _app2.app.test_client()
check("with a token configured POST /api/halt without it -> 401 and NOT halted",
      c2.post("/api/halt", json={"reason": "x"}).status_code == 401 and not qe.PAPER_HALT.halted)
check("with the token it works", c2.post("/api/halt", json={"reason": "x"}, headers={"Authorization": "Bearer rc2-token"}).status_code == 200
      and qe.PAPER_HALT.halted)
check("release without the token -> 401 and STILL halted", c2.post("/api/halt/release", json={"reason": "x"}).status_code == 401 and qe.PAPER_HALT.halted)
qe.PAPER_HALT.release("test", "cleanup")
os.environ.pop("QUANTEX_API_TOKEN", None)
sys.modules.pop("app", None)

# ---- existing positions are neither closed nor altered, and no exchange is touched
b = strategy_route_fills()
before = dict(b._active_trade)
sp = Spy()
b.executor = sp
qe.PAPER_HALT.activate("test", "positions check")
b._execute({"final_signal": "BUY"}, types.SimpleNamespace(trade_allowed=True))        # refused: position already open
check("halt does not close, delete or modify an open simulated position", b._active_trade == before)
qe.PAPER_HALT.release("test", "cleanup")
check("halt made no exchange cancellation/order call (there is no exchange)", sp.calls == [])

# ---- concurrency: no fill can START after the halt was acknowledged
print("=" * 70); print("F-06 -- concurrency: no fill after the halt is acknowledged"); print("=" * 70)
engine = qe.ExecutionEngine(cfg())
broker = qe.BrokerAdapter("paper")
log_lock = threading.Lock()
attempts = []          # (start_ns, kind, success)
stop = threading.Event()


def hammer(kind):
    while not stop.is_set():
        t0 = time.perf_counter_ns()
        if kind == "engine":
            ok = engine.place_order("BTC/USDT", "buy", 0.001, "market", 100.0).success
        elif kind == "bracket":
            ok = engine.place_bracket("BTC/USDT", "buy", 0.001, 100.0, 95.0, 110.0).get("success")
        else:
            ok = broker.place_order("BTC/USDT", "buy", 0.001, 100.0, 95.0, 110.0).get("success")
        with log_lock:
            attempts.append((t0, kind, bool(ok)))


threads = [threading.Thread(target=hammer, args=(k,), daemon=True) for k in ("engine", "bracket", "broker") * 3]
for t in threads:
    t.start()
time.sleep(0.25)
qe.PAPER_HALT.activate("test", "concurrency")
ack_ns = time.perf_counter_ns()
fills_at_ack = len(broker._fills)
time.sleep(0.35)
stop.set()
for t in threads:
    t.join(timeout=5)
before_ack = [a for a in attempts if a[0] <= ack_ns]
after_ack = [a for a in attempts if a[0] > ack_ns]
check(f"hammered by 9 threads: {len(before_ack)} attempts before the halt, {len(after_ack)} after", len(before_ack) > 50 and len(after_ack) > 50)
check("some fills were accepted BEFORE the halt (the test really exercised concurrent fills)", any(a[2] for a in before_ack))
check("ZERO fills were accepted by any call that STARTED after the halt was acknowledged (all three routes)",
      not any(a[2] for a in after_ack))
check("the strategy route's fill ledger did not grow after the acknowledgement", len(broker._fills) == fills_at_ack)
qe.PAPER_HALT.release("test", "cleanup")

# ══ F-05 -- scanner lifecycle ═══════════════════════════════════════════
print("=" * 70); print("F-05 -- scanner startup/shutdown lifecycle"); print("=" * 70)


class W:
    def __init__(self, name, fail=None, block=None):
        self.name, self.fail, self.block = name, fail, block
        self.shutdowns = 0
        self.startups = 0
        self.error = None
        self.bot = None

    def startup(self, *a):
        self.startups += 1
        if self.block is not None:
            self.block.wait(20)
        if self.fail is not None:
            raise self.fail
        return True

    def shutdown(self):
        self.shutdowns += 1


class DB:
    def __init__(self): self.backups = 0
    def backup_rotate(self, max_backups=5): self.backups += 1


def scanner(workers):
    sc = ms.MultiSymbolScanner.__new__(ms.MultiSymbolScanner)
    sc._stop_flag = threading.Event(); sc._thread = None; sc._scanner_status = "idle"
    sc._finalize_lock = threading.Lock(); sc._finalized = False
    sc._lifecycle_lock = threading.RLock(); sc._session = 0; sc.last_error = None
    sc.workers = {w.name: w for w in workers}
    sc.trade_db = DB(); sc.journal = None; sc.port_guardian = None
    sc.events = []; sc._emit = lambda e: sc.events.append(e)
    sc.cycle_count = 0
    sc._run_one_cycle = lambda: None
    sc._periodic_maintenance = lambda: None
    sc._seconds_until_next_candle = lambda t: 30
    return sc


def settle(sc, secs=5):
    if sc._thread:
        sc._thread.join(timeout=secs)


qe.SHUTDOWN_EVENT.clear()
# (1) worker 1 starts, worker 2 raises
w1, w2 = W("A"), W("B", fail=RuntimeError("worker B exploded"))
sc = scanner([w1, w2]); sc.start(); settle(sc)
types_ = [e.get("type") for e in sc.events]
check("startup failure: status is the truthful 'error' (not 'stopped')", sc._scanner_status == "error")
check("error details recorded: phase, exception type, message",
      sc.last_error and sc.last_error["phase"] == "startup" and sc.last_error["exception"] == "RuntimeError"
      and "worker B exploded" in sc.last_error["detail"])
check("the worker that had ALREADY started was shut down exactly once", w1.shutdowns == 1)
check("state backup ran exactly once", sc.trade_db.backups == 1)
check("events tell the truth: worker_start_failed/scanner_error then cleanup_complete; NO 'scanner_stopped'",
      "scanner_error" in types_ and "scanner_cleanup_complete" in types_ and "scanner_stopped" not in types_)
check("the status survives the cleanup and a later stop() (still 'error'; stop reports already-terminal)",
      sc.stop() is True and sc._scanner_status == "error" and sc._reconcile_status() == "error"
      and w1.shutdowns == 1 and sc.trade_db.backups == 1)
check("scanner thread has exited (no leaked thread)", not sc._thread.is_alive())

# (2) SystemExit from a worker is handled the same way
w1, w2 = W("A"), W("B", fail=SystemExit("insufficient data"))
sc = scanner([w1, w2]); sc.start(); settle(sc)
check("SystemExit during startup -> 'error' + worker A cleaned up once",
      sc._scanner_status == "error" and w1.shutdowns == 1 and sc.last_error["exception"] == "SystemExit")

# (3) loop crash
w1 = W("A"); sc = scanner([w1])
sc._periodic_maintenance = lambda: (_ for _ in ()).throw(RuntimeError("maintenance exploded"))
sc.start(); settle(sc)
check("loop crash: status 'crashed' with details, workers cleaned up once, backup once",
      sc._scanner_status == "crashed" and sc.last_error["phase"] == "loop" and w1.shutdowns == 1 and sc.trade_db.backups == 1)

# (4) repeated start/stop sequences
w1, w2 = W("A"), W("B"); sc = scanner([w1, w2])
sessions = []
for i in range(4):
    ok = sc.start(); sessions.append(sc._session); time.sleep(0.15)
    status_running = sc._scanner_status
    stopped = sc.stop(join_timeout=5)
    check(f"cycle {i+1}: start()->True, status 'running', stop()->True, status 'stopped'",
          ok is True and status_running == "running" and stopped is True and sc._scanner_status == "stopped")
check("every session shut each worker down exactly once (4 sessions -> 4 shutdowns, 4 backups)",
      w1.shutdowns == 4 and w2.shutdowns == 4 and sc.trade_db.backups == 4)
check("session ids are distinct and increasing", sessions == [1, 2, 3, 4])
check("stop() twice is idempotent (no extra cleanup)", sc.stop() is True and w1.shutdowns == 4)
check("start() while running is refused and changes nothing",
      sc.start() is True and sc.start() is False and sc._session == 5)
sc.stop(join_timeout=5)

# (5) startup failure, then a clean restart works
w1, w2 = W("A"), W("B", fail=RuntimeError("first time fails")); sc = scanner([w1, w2]); sc.start(); settle(sc)
w2.fail = None
check("restart after a startup failure starts a new session cleanly",
      sc.start() is True and (time.sleep(0.2) or True) and sc._scanner_status == "running" and sc.last_error is None)
sc.stop(join_timeout=5)
check("...and that session ends 'stopped' with its own single cleanup", sc._scanner_status == "stopped" and w1.shutdowns == 2)

# (6) blocking startup: stop() must not claim completion; start() must not overlap; cleanup completes later
gate = threading.Event()
w1 = W("A", block=gate); sc = scanner([w1]); sc.start(); time.sleep(0.2)
done = sc.stop(join_timeout=0.3)
check("blocked in a long call: stop() returns False and status stays 'stopping' (not falsely 'stopped')",
      done is False and sc._scanner_status == "stopping" and w1.shutdowns == 0)
thread_before = sc._thread
check("start() during 'stopping' is refused: no second thread, status unchanged",
      sc.start() is False and sc._thread is thread_before and sc._scanner_status == "stopping" and sc._session == 1)
qe.SHUTDOWN_EVENT.set()
gate.set()
settle(sc)
check("when the blocking call returns, cleanup completes automatically exactly once -> 'stopped'",
      sc._scanner_status == "stopped" and w1.shutdowns == 1 and sc.trade_db.backups == 1)
check("a new session can then be started", sc.start() is True)
sc.stop(join_timeout=5)

# (7) stale-session cleanup can never touch a newer session
w1 = W("A"); sc = scanner([w1]); sc.start(); time.sleep(0.15); sc.stop(join_timeout=5)
old = sc._session
sc.start(); time.sleep(0.15)
qe.SHUTDOWN_EVENT.set()
sc._finalize_stop_once(old)
check("a late cleanup for an OLD session is a no-op: workers of the new session untouched",
      w1.shutdowns == 1 and sc._scanner_status == "running" and sc.trade_db.backups == 1)
check("...and it does not clear the shutdown event that belongs to the current session", qe.SHUTDOWN_EVENT.is_set())
qe.SHUTDOWN_EVENT.clear()
sc.stop(join_timeout=5)
check("the new session still shuts down normally afterwards", sc._scanner_status == "stopped" and w1.shutdowns == 2)

# (8) a thread that died abnormally without cleanup is cleaned up by the next start()
w1 = W("A"); sc = scanner([w1])
sc._thread = threading.Thread(target=lambda: None); sc._thread.start(); sc._thread.join()
sc._scanner_status = "crashed"; sc._finalized = False; sc._session = 3
sc.start(); time.sleep(0.15)
check("start() first completes the unfinished cleanup of the dead previous session (worker shut down once)",
      w1.shutdowns == 1 and sc._session == 4 and sc._scanner_status == "running")
sc.stop(join_timeout=5)

# (9) HTTP truthfulness
fake = types.SimpleNamespace(is_running=lambda: True, stop=lambda: False, cycle_count=7)
sys.modules.pop("app", None)
import app as _app3  # noqa: E402
_app3.SCANNER = fake
r = _app3.app.test_client().post("/api/stop", json={})
check("/api/stop while the thread is blocked -> HTTP 202 'stopping' (never 'stopped')",
      r.status_code == 202 and r.get_json()["status"] == "stopping")
fake2 = types.SimpleNamespace(is_running=lambda: True, stop=lambda: True, cycle_count=7)
_app3.SCANNER = fake2
r = _app3.app.test_client().post("/api/stop", json={})
check("/api/stop after a completed shutdown -> 200 'stopped'", r.status_code == 200 and r.get_json()["status"] == "stopped")

# (10) status summary carries the failure + halt (needs a real object)
sc = scanner([W("A")])
sc.base_cfg = {}; sc.started_at = None; sc.last_cycle_at = None; sc.watchlist = ["A"]; sc.timeframe = "5m"
sc.milestones_hit = []; sc.candle_gate = types.SimpleNamespace(stats=lambda: {})
for w in sc.workers.values():
    w.status_snapshot = lambda: {}
sc.last_error = {"phase": "startup", "detail": "x"}; sc._scanner_status = "error"
ss = sc.status_summary()
check("status_summary reports last_error and the shared execution_halt",
      ss["last_error"]["phase"] == "startup" and "halted" in ss["execution_halt"] and ss["scanner_status"] == "error")

print("=" * 70)
if FAILURES:
    print(f"RESULT: {len(FAILURES)} FAILURE(S):")
    for x in FAILURES:
        print("  -", x)
    sys.exit(1)
print("ALL TESTS PASSED")
sys.exit(0)
