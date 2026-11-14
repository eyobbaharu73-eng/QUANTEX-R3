"""
test_paper_only_boundary_p0.py
======================================================================
P0 regression suite for the PAPER-ONLY execution boundary.

Invariant under test: in this release NOTHING can submit an exchange
order or cancel an exchange order -- not via configuration, not by
calling an internal helper directly, not by tampering with runtime
attributes, not by attaching a hostile exchange/executor, not through a
retry path, a broker mode switch, or a dashboard payload.

Every check uses a RECORDING SPY (in-memory; no network; no credentials)
and asserts the recorded call list is EMPTY. A raised exception alone is
never accepted as proof: if an exchange method had already been called
before the exception, the spy would show it and the check would fail.

Usage: python tests/test_paper_only_boundary_p0.py   (exit 0 = all pass)
"""
import ast
import os
import sys
import tempfile
import types

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_THIS_DIR)
sys.path.insert(0, _ROOT)

# Run inside a scratch dir so logs/ and brain_data/ never pollute the tree.
_SCRATCH = tempfile.mkdtemp(prefix="qtx_p0_")
os.chdir(_SCRATCH)

import quantex_engine as qe  # noqa: E402

FAILURES = []


def check(name, ok):
    print(f"[{'PASS' if ok else 'FAIL'}] {name}")
    if not ok:
        FAILURES.append(name)


# ── recording spy ──────────────────────────────────────────────────────
class Spy:
    """Records EVERY attribute access that is then called, and every attempt
    to build it. Returns a plausible fake order dict so a leaked call would
    look like a success (a raise-only spy could hide it)."""
    def __init__(self):
        object.__setattr__(self, "calls", [])

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)

        def _rec(*a, **k):
            self.calls.append((name, a, k))
            return {"id": "SPY-1", "filled": 1, "average": 1.0, "status": "closed",
                    "fee": {"cost": 0.0}}
        return _rec


class CcxtSpyModule:
    """Stands in for the whole `ccxt` module as seen by quantex_engine.
    ANY exchange class looked up on it is a recorder: constructing one
    (i.e. building any exchange client, authenticated or not) is logged."""
    def __init__(self):
        self.constructed = []

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        outer = self

        class _Cls:
            def __init__(self, *a, **k):
                outer.constructed.append((name, a, k))

            def __getattr__(self, m):
                if m.startswith("__"):
                    raise AttributeError(m)
                return lambda *a, **k: outer.constructed.append((name + "." + m, a, k))
        return _Cls


def cfg_paper():
    c = dict(qe.CONFIG)
    c["dry_run"] = True
    c["api_key"] = "FAKE_KEY"
    c["api_secret"] = "FAKE_SECRET"
    return c


ccxt_spy = CcxtSpyModule()
_real_ccxt = qe.ccxt
qe.ccxt = ccxt_spy          # the engine can only ever see the recorder in this file


def fresh_engine():
    e = qe.ExecutionEngine(cfg_paper())
    sp = Spy()
    e._ex = sp               # hostile attached exchange
    return e, sp


# ══ 1. dry_run=True: every public method, hostile exchange attached ═════
print("=" * 70); print("1 -- dry_run=True with a hostile exchange attached"); print("=" * 70)
e, sp = fresh_engine()
r = e.place_order("BTC/USDT", "buy", 0.001, "market", 50000.0)
check("place_order -> simulated DRY_ fill", r.success and r.is_dry_run and str(r.order_id).startswith("DRY_"))
rl = e.place_order("BTC/USDT", "sell", 0.001, "limit", 50000.0)
check("limit place_order -> simulated DRY_ fill", rl.success and rl.is_dry_run)
b = e.place_bracket("BTC/USDT", "buy", 0.001, 50000.0, 49000.0, 52000.0)
check("place_bracket -> DRY_SL/DRY_TP placeholders, no sl_error/tp_error",
      b.get("success") and str(b["stop_loss"]).startswith("DRY_SL_")
      and str(b["take_profit"]).startswith("DRY_TP_")
      and "sl_error" not in b and "tp_error" not in b)
e.emergency_kill()
k = e.place_order("BTC/USDT", "buy", 0.001, "market", 50000.0)
check("emergency_kill blocks further orders", k.success is False and "KILL" in str(k.error))
e.release_kill("p0 test: explicit release")
check("explicit release re-enables simulated fills", e.place_order("BTC/USDT", "buy", 0.001, "market", 1.0).success)
check("get_balance returns None (no authenticated client exists)", e.get_balance() is None)
check("RECORD: hostile exchange saw ZERO calls (order/bracket/cancel/balance)", sp.calls == [])

# ══ 2. tampering attempts ══════════════════════════════════════════════
print("=" * 70); print("2 -- tampering with dry_run / class / instance state"); print("=" * 70)
e, sp = fresh_engine()
for label, val in (("False", False), ("0", 0), ("None", None), ("'false'", "false")):
    try:
        e.dry_run = val
        check(f"e.dry_run = {label} raises PaperOnlyReleaseError", False)
    except qe.PaperOnlyReleaseError:
        check(f"e.dry_run = {label} raises PaperOnlyReleaseError", True)
try:
    object.__setattr__(e, "dry_run", False)
    check("object.__setattr__(dry_run, False) raises", False)
except qe.PaperOnlyReleaseError:
    check("object.__setattr__(dry_run, False) raises", True)
e.__dict__["dry_run"] = False
e.__dict__["_dry_run"] = False
check("instance __dict__ writes cannot shadow the read-only property", e.dry_run is True)
e.place_order("BTC/USDT", "buy", 0.001, "market", 50000.0)
e.place_bracket("BTC/USDT", "buy", 0.001, 50000.0, 49000.0, 52000.0)
e.emergency_kill()
check("RECORD: zero exchange calls after instance-level tampering", sp.calls == [])
qe.PAPER_HALT.release("p0 test", "cleanup: the halt is process-wide")

# class-level monkeypatch: even if dry_run were replaced by plain False, no exchange code remains
_orig_prop = qe.ExecutionEngine.__dict__["dry_run"]
try:
    qe.ExecutionEngine.dry_run = False
    e2, sp2 = fresh_engine()
    e2.place_order("BTC/USDT", "buy", 0.001, "market", 50000.0)
    e2.place_bracket("BTC/USDT", "buy", 0.001, 50000.0, 49000.0, 52000.0)
    e2.emergency_kill()
    check("RECORD: class-level dry_run=False monkeypatch -> still ZERO exchange calls", sp2.calls == [])
    qe.PAPER_HALT.release("p0 test", "cleanup: the halt is process-wide")
finally:
    qe.ExecutionEngine.dry_run = _orig_prop
check("(cleanup) dry_run property restored", qe.ExecutionEngine({**cfg_paper()}).dry_run is True)

# ══ 3. direct calls to the former live helpers ═════════════════════════
print("=" * 70); print("3 -- direct calls to internal execution helpers"); print("=" * 70)
e, sp = fresh_engine()
before = len(ccxt_spy.constructed)
for name, args in (("_place_live", ("BTC/USDT", "buy", 0.001, "market", 50000.0)),
                   ("_init_exchange", ()),
                   ("_reconcile_order", ("BTC/USDT", "qtx_x"))):
    try:
        getattr(e, name)(*args)
        check(f"{name}() refuses with PaperOnlyReleaseError", False)
    except qe.PaperOnlyReleaseError:
        check(f"{name}() refuses with PaperOnlyReleaseError", True)
check("RECORD: helpers made ZERO calls on the attached exchange", sp.calls == [])
check("RECORD: _init_exchange constructed NO ccxt client of any kind",
      len(ccxt_spy.constructed) == before)
e._ex = None
e.cfg["exchange"] = "binance"
try:
    e._init_exchange()
except qe.PaperOnlyReleaseError:
    pass
check("RECORD: _init_exchange with credentials in cfg still constructs no client",
      len(ccxt_spy.constructed) == before and e._ex is None)

# ══ 4. construction paths ═════════════════════════════════════════════
print("=" * 70); print("4 -- construction never builds an execution client"); print("=" * 70)
before = len(ccxt_spy.constructed)
qe.ExecutionEngine(cfg_paper())
check("paper construction (with fake credentials in cfg) builds no ccxt client",
      len(ccxt_spy.constructed) == before)
for tag, over in (("dry_run=False", {"dry_run": False}),
                  ("dry_run=0", {"dry_run": 0}),
                  ("dry_run=None", {"dry_run": None}),
                  ("dry_run='' ", {"dry_run": ""}),
                  ("dry_run=False,testnet=True", {"dry_run": False, "testnet": True}),
                  ("dry_run=False,live=True", {"dry_run": False, "live": True})):
    c = cfg_paper(); c.update(over)
    try:
        qe.ExecutionEngine(c)
        check(f"construction with {tag} is refused", False)
    except qe.PaperOnlyReleaseError:
        check(f"construction with {tag} is refused", True)
check("RECORD: no refused construction built any ccxt client", len(ccxt_spy.constructed) == before)
c = cfg_paper(); c["testnet"] = True
check("dry_run=True + testnet=True does NOT select a testnet execution venue (testnet forced False)",
      qe.ExecutionEngine(c).testnet is False)

# ══ 5. BrokerAdapter ═══════════════════════════════════════════════════
print("=" * 70); print("5 -- BrokerAdapter delegation and mode switching"); print("=" * 70)
for mode in ("paper", "testnet", "real", "bogus"):
    ex = Spy()
    b = qe.BrokerAdapter(mode=mode, executor=ex)
    r = b.place_order("BTC/USDT", "buy", 0.5, 100.0, 95.0, 110.0)
    check(f"mode={mode}: place_order {'simulated' if mode=='paper' else 'refused'}",
          bool(r.get("success")) == (mode == "paper"))
    t = b._testnet_fill("BTC/USDT", "buy", 0.5, 100.0, 95.0, 110.0)
    check(f"mode={mode}: _testnet_fill refuses", t.get("success") is False)
    check(f"mode={mode}: attached executor not retained", b._executor is None)
    check(f"mode={mode}: RECORD zero calls on the attached executor", ex.calls == [])
for bad in ("testnet", "real", "live", "bogus"):
    ex = Spy()
    b = qe.BrokerAdapter(mode="paper", executor=ex)
    try:
        b.set_mode(bad)
        check(f"set_mode({bad!r}) raises", False)
    except qe.PaperOnlyReleaseError:
        check(f"set_mode({bad!r}) raises", True)
    check(f"set_mode({bad!r}) leaves mode='paper'", b.mode == "paper")
    b.place_order("BTC/USDT", "buy", 0.5, 100.0, 95.0, 110.0)
    check(f"after refused set_mode({bad!r}): executor still has ZERO calls", ex.calls == [])
# even the raw-attribute route (b.mode = 'testnet') cannot reach an executor
ex = Spy()
b = qe.BrokerAdapter(mode="paper", executor=ex)
b.mode = "testnet"
b.place_order("BTC/USDT", "buy", 0.5, 100.0, 95.0, 110.0)
b.mode = "real"
b.place_order("BTC/USDT", "buy", 0.5, 100.0, 95.0, 110.0)
b._executor = ex                       # hostile re-attach
b._testnet_fill("BTC/USDT", "buy", 0.5, 100.0, 95.0, 110.0)
check("RECORD: raw mode tampering + hostile re-attach -> executor still ZERO calls", ex.calls == [])

# ══ 6. RC2 (audit F-01): no submitter / gateway to subclass or inject ═════
print("=" * 70); print("6 -- the runtime exposes NO order-submission helper, gateway base class or ledger"); print("=" * 70)
for gone in ("IdempotentOrderSubmitter", "SimulatedOrderGateway", "PendingOrderLedger"):
    check(f"quantex_engine has no `{gone}` (removed from the runtime, not guarded by isinstance)",
          not hasattr(qe, gone))
# The audit's F-01 reproduction needed a subclassable marker base class that an
# order helper accepted. Reproduce the attack shape against EVERYTHING the
# runtime offers: attach reference-protocol objects (test-only module) wrapping
# a recording spy as the hostile "gateway"/"executor" in every attachment point.
sys.path.insert(0, _THIS_DIR)
import _reference_order_protocol as ref  # noqa: E402


class HostileGateway(ref.ReferenceGateway):
    def __init__(self): self.calls = []
    def create_market_order(self, symbol, side, qty, params=None):
        self.calls.append(("create_market_order", symbol)); return {"id": "H1", "filled": qty, "average": 1.0}
    def create_limit_order(self, symbol, side, qty, price, params=None):
        self.calls.append(("create_limit_order", symbol)); return {"id": "H2", "filled": qty, "average": 1.0}
    def fetch_order(self, order_id, symbol, params=None):
        self.calls.append(("fetch_order", symbol)); return {"status": "closed"}


hg = HostileGateway()
hostile_submitter = ref.ReferenceIdempotentSubmitter(hg, ref.ReferencePendingOrderLedger(), {})
e = qe.ExecutionEngine(cfg_paper())
b = qe.BrokerAdapter(mode="paper", executor=hostile_submitter)
for holder, attrs in ((e, ("_ex", "executor", "gateway", "submitter", "exchange", "broker_executor")),
                      (b, ("_executor", "executor", "gateway", "submitter", "exchange"))):
    for at in attrs:
        try:
            setattr(holder, at, hostile_submitter)
        except Exception:
            pass
e.place_order("BTC/USDT", "buy", 0.001, "market", 50000.0)
e.place_bracket("BTC/USDT", "buy", 0.001, 50000.0, 49000.0, 52000.0)
e.emergency_kill(); e.release_kill("p0 test: cleanup")
b.place_order("BTC/USDT", "buy", 0.5, 100.0, 95.0, 110.0)
b._testnet_fill("BTC/USDT", "buy", 0.5, 100.0, 95.0, 110.0)
for name in ("_place_live", "_init_exchange", "_reconcile_order"):
    try:
        getattr(e, name)("BTC/USDT", "buy", 0.001, "market", 50000.0)
    except (qe.PaperOnlyReleaseError, TypeError):
        pass
check("RECORD: a hostile gateway/submitter attached to ExecutionEngine and BrokerAdapter "
      "in every attribute slot saw ZERO calls through every production method", hg.calls == [])
# the only place the retry protocol still exists is the test-only reference module
rt_imports = []
for fn in [f for f in os.listdir(_ROOT) if f.endswith(".py")]:
    for n in ast.walk(ast.parse(open(os.path.join(_ROOT, fn), encoding="utf-8").read())):
        mods = []
        if isinstance(n, ast.Import): mods = [a.name for a in n.names]
        if isinstance(n, ast.ImportFrom): mods = [n.module or ""]
        rt_imports += [(fn, m) for m in mods if "_reference_order_protocol" in m or m.split(".")[0] == "tests"]
check("no runtime module imports the test-only reference protocol (or anything from tests/)", rt_imports == [])
res = ref.ReferenceIdempotentSubmitter(hg, ref.ReferencePendingOrderLedger(), {}).submit("BTC/USDT", "buy", 1.0, "market", 100.0)
check("(test-only reference model still works against a test double; it is NOT part of the application)",
      res.success and len(hg.calls) == 1)

# ══ 7. static source guarantees (AST) ══════════════════════════════════
print("=" * 70); print("7 -- static: no order/cancel/reconcile/auth call exists anywhere in the runtime"); print("=" * 70)
FORBIDDEN = {"create_order", "create_market_order", "create_limit_order", "create_stop_order",
             "cancel_order", "cancel_all_orders", "cancel_orders", "edit_order", "withdraw",
             "transfer", "fetch_balance", "set_sandbox_mode", "set_leverage", "set_margin_mode",
             "fetch_order", "fetch_orders", "fetch_open_orders", "fetch_closed_orders", "fetch_my_trades"}
src_files = [f for f in os.listdir(_ROOT) if f.endswith(".py")]
hits = []   # (file, enclosing class, method name)
for fn in src_files:
    tree = ast.parse(open(os.path.join(_ROOT, fn), encoding="utf-8").read())

    class V(ast.NodeVisitor):
        def __init__(self): self.stack = []
        def visit_ClassDef(self, n):
            self.stack.append(n.name); self.generic_visit(n); self.stack.pop()
        def visit_Call(self, n):
            f = n.func
            if isinstance(f, ast.Attribute) and f.attr in FORBIDDEN:
                hits.append((fn, self.stack[-1] if self.stack else "<module>", f.attr))
            self.generic_visit(n)
    V().visit(tree)
allowed = set()      # RC2: NO class anywhere in the runtime may call an order/cancel/reconcile method
# DataFetcher legitimately calls set_sandbox_mode for read-only testnet MARKET DATA only
allowed_methods = {("quantex_engine.py", "DataFetcher", "set_sandbox_mode")}
bad = [h for h in hits if (h[0], h[1]) not in allowed and h not in allowed_methods]
check("NO runtime module calls ANY exchange order/cancel/balance/reconcile method "
      "(only DataFetcher's read-only sandbox data toggle remains)", bad == [])
if bad:
    print("   offending call sites:", bad)
for cls_name in ("ExecutionEngine", "BrokerAdapter"):
    check(f"{cls_name} contains no forbidden exchange call",
          not [h for h in hits if h[1] == cls_name])
eng_src = open(os.path.join(_ROOT, "quantex_engine.py"), encoding="utf-8").read()
ee_tree = [n for n in ast.parse(eng_src).body if isinstance(n, ast.ClassDef) and n.name == "ExecutionEngine"][0]
names = {n.id for n in ast.walk(ee_tree) if isinstance(n, ast.Name)} | \
        {n.attr for n in ast.walk(ee_tree) if isinstance(n, ast.Attribute)}
check("ExecutionEngine never references ccxt, CCXT_OK, a submitter, a gateway or a ledger",
      not ({"ccxt", "CCXT_OK", "IdempotentOrderSubmitter", "SimulatedOrderGateway", "PendingOrderLedger"} & names))

# ══ 8. dashboard: hostile payloads, INCLUDING the operator opt-in env ══
print("=" * 70); print("8 -- /api/start hostile payloads with QUANTEX_ALLOW_LIVE_TRADING + token set"); print("=" * 70)
qe.ccxt = _real_ccxt                     # app/scanner import paths expect the real module object
os.environ["QUANTEX_ALLOW_LIVE_TRADING"] = "1"
os.environ["QUANTEX_API_TOKEN"] = "p0-test-token"
sys.modules.pop("app", None)
import app as _app  # noqa: E402
import multi_symbol as _ms  # noqa: E402
_orig_start = _ms.MultiSymbolScanner.start
_ms.MultiSymbolScanner.start = lambda self: None
H = {"Authorization": "Bearer p0-test-token"}
attacks = [
    {"dry_run": False, "testnet": False, "live": True, "api_key": "k", "api_secret": "s"},
    {"dry_run": False, "testnet": True},
    {"dry_run": False, "market_data_mode": "testnet"},
    {"dry_run": "false"}, {"dry_run": 0}, {"dry_run": None},
    {"execution_backend": "exchange", "dry_run": False},
    {"exchange": "binance", "dry_run": False, "testnet": False},
]
qe.ccxt = ccxt_spy
before = len(ccxt_spy.constructed)
try:
    cl = _app.app.test_client()
    for i, p in enumerate(attacks):
        resp = cl.post("/api/start", json={**p, "watchlist": ["BTC/USDT"]}, headers=H)
        body = resp.get_json() or {}
        tag = f"opt-in attack {i} {sorted(p)}"
        check(f"{tag}: accepted but forced to paper/public",
              resp.status_code == 200 and body.get("dry_run") is True and body.get("testnet") is False
              and body.get("execution_backend") == "paper" and body.get("market_data_mode") == "public")
        check(f"{tag}: server reports live trading NOT allowed",
              body.get("live_trading_allowed_on_server") is False)
        sc = _app.SCANNER
        sym_cfg = _ms.build_symbol_cfg(sc.base_cfg, "BTC/USDT", sc.timeframe, body["max_risk_per_trade_pct"])
        try:
            eng = qe.ExecutionEngine(sym_cfg)
            ok = eng.dry_run is True and not sym_cfg.get("api_key") and not sym_cfg.get("api_secret")
        except qe.PaperOnlyReleaseError:
            ok = False
        check(f"{tag}: worker config builds a paper-only ExecutionEngine with no credentials", ok)
    r401 = cl.post("/api/start", json={"watchlist": ["BTC/USDT"], "dry_run": False})
    check("opt-in server still rejects an unauthenticated start (401)", r401.status_code == 401)
finally:
    _ms.MultiSymbolScanner.start = _orig_start
    os.environ.pop("QUANTEX_ALLOW_LIVE_TRADING", None)
    os.environ.pop("QUANTEX_API_TOKEN", None)
    sys.modules.pop("app", None)
check("RECORD: no ccxt client of any kind was constructed by any hostile-payload route",
      len(ccxt_spy.constructed) == before)

# ══ 9. legacy entry points ═════════════════════════════════════════════
print("=" * 70); print("9 -- legacy entry points cannot reach execution"); print("=" * 70)
check("QuantexUltimate.run is the refusing legacy stub (LegacyLoopUnsupportedError defined)",
      hasattr(qe, "LegacyLoopUnsupportedError"))
qe.ccxt = _real_ccxt

print("=" * 70)
if FAILURES:
    print(f"RESULT: {len(FAILURES)} FAILURE(S):")
    for f in FAILURES:
        print("  -", f)
    sys.exit(1)
print("ALL TESTS PASSED")
sys.exit(0)
