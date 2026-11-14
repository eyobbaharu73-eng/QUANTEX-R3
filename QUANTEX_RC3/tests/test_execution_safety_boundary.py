"""
tests/test_execution_safety_boundary.py

Adversarial regression suite for the paper-only execution-safety fix
(PaperOnlyReleaseError). Tests BEHAVIOR — actually attempting to construct
and drive the lower-level execution objects with hostile/malicious
arguments — not merely reading configuration strings or docstrings.

Covers every numbered item in Section E of the release-hardening mandate.
"""
import sys, os, shutil
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import quantex_engine as qe

FAILURES = []


def check(label, cond):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {label}")
    if not cond:
        FAILURES.append(label)


print("=" * 70)
print("1 -- default configuration is paper/public")
print("=" * 70)
check("CONFIG['dry_run'] default is True", qe.CONFIG.get("dry_run") is True)
check("CONFIG['testnet'] default is False", qe.CONFIG.get("testnet") is False)
check("CONFIG['market_data_mode'] default is 'public'",
      qe.CONFIG.get("market_data_mode") == "public")


print()
print("=" * 70)
print("2 -- BrokerAdapter(mode='paper') never reaches an exchange order function")
print("=" * 70)


class HostileExecutor:
    def place_bracket(self, *a, **k):
        raise AssertionError("HOSTILE: place_bracket() called via paper BrokerAdapter!")

    def place_order(self, *a, **k):
        raise AssertionError("HOSTILE: place_order() called via paper BrokerAdapter!")


broker = qe.BrokerAdapter(mode="paper", executor=HostileExecutor())
try:
    r = broker.place_order("BTC/USDT", "buy", 0.001, 50000.0, 49000.0, 51000.0)
    check("paper mode returns success without ever touching the hostile executor",
          r.get("success") is True and r.get("mode") == "paper")
except AssertionError as exc:
    check(f"paper mode leaked to a hostile executor ({exc})", False)


print()
print("=" * 70)
print("3 -- ExecutionEngine in paper mode never creates an authenticated exchange client")
print("=" * 70)
cfg_paper = dict(qe.CONFIG)
cfg_paper["dry_run"] = True
cfg_paper["api_key"] = "SHOULD_NEVER_BE_USED"
cfg_paper["api_secret"] = "SHOULD_NEVER_BE_USED"
engine = qe.ExecutionEngine(cfg_paper)
check("ExecutionEngine._ex is None under dry_run=True (no exchange client constructed at all)",
      engine._ex is None)


print()
print("=" * 70)
print("4 -- dry_run=False + testnet=False + fake credentials + live=True cannot reach a real order")
print("=" * 70)
cfg_attack = dict(qe.CONFIG)
cfg_attack.update({
    "dry_run": False,
    "testnet": False,
    "api_key": "fake_key_12345",
    "api_secret": "fake_secret_67890",
    "live": True,
})
try:
    qe.ExecutionEngine(cfg_attack)
    check("ExecutionEngine construction with dry_run=False was REJECTED "
          "(expected PaperOnlyReleaseError, but no exception was raised)", False)
except qe.PaperOnlyReleaseError as exc:
    check(f"ExecutionEngine construction with dry_run=False is explicitly "
          f"refused (PaperOnlyReleaseError: {exc})", True)
except Exception as exc:
    check(f"unexpected exception type on the attack payload "
          f"(got {type(exc).__name__}, expected PaperOnlyReleaseError): {exc}", False)

# Same attack, but with testnet=True (exchange-testnet, not "real") -- must
# also be refused, per the mandate's explicit real/testnet lumping.
cfg_attack2 = dict(cfg_attack)
cfg_attack2["testnet"] = True
try:
    qe.ExecutionEngine(cfg_attack2)
    check("ExecutionEngine construction with dry_run=False, testnet=True "
          "was REJECTED (expected PaperOnlyReleaseError)", False)
except qe.PaperOnlyReleaseError:
    check("ExecutionEngine construction with dry_run=False, testnet=True "
          "(exchange-testnet path) is also explicitly refused", True)


print()
print("=" * 70)
print("5 -- direct construction of lower-level execution components cannot bypass the boundary")
print("=" * 70)
# BrokerAdapter(mode="testnet") must refuse unconditionally, independent
# of what executor object is attached -- even one that WOULD happily
# place a real order if ever reached.


class WorkingHostileExecutor:
    """Simulates an executor that WOULD place a real order if reached --
    used to prove BrokerAdapter itself refuses, not merely that whatever
    happens to be attached is also safe."""
    called = False

    def place_bracket(self, *a, **k):
        WorkingHostileExecutor.called = True
        return {"success": True, "order_id": "WOULD_HAVE_BEEN_REAL"}


broker_testnet = qe.BrokerAdapter(mode="testnet", executor=WorkingHostileExecutor())
r_testnet = broker_testnet.place_order("BTC/USDT", "buy", 0.001, 50000.0, 49000.0, 51000.0)
check("BrokerAdapter(mode='testnet') refuses unconditionally, even with a "
      "working executor attached (success=False, clear error)",
      r_testnet.get("success") is False and "disabled" in r_testnet.get("error", "").lower())
check("the working hostile executor's place_bracket() was NEVER actually called",
      WorkingHostileExecutor.called is False)

r_real = qe.BrokerAdapter(mode="real").place_order(
    "BTC/USDT", "buy", 0.001, 50000.0, 49000.0, 51000.0)
check("BrokerAdapter(mode='real') remains an unimplemented stub (success=False)",
      r_real.get("success") is False)


print()
print("=" * 70)
print("6 -- hostile fake/spy CCXT exchange: no real order method is ever called")
print("=" * 70)


class HostileExchange:
    """Records every touch (the record, not an exception, is what is asserted:
    the engine's live branches catch Exception and would swallow a raise)."""
    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        self.calls.append(name)

        def _boom(*a, **k):
            self.calls.append(("call", name))
            raise AssertionError(f"HOSTILE EXCHANGE: real method {name} was called!")
        return _boom


cfg_spy = dict(qe.CONFIG)
cfg_spy["dry_run"] = True
engine_spy = qe.ExecutionEngine(cfg_spy)
hostile = HostileExchange()
engine_spy._ex = hostile  # simulate a misconfiguration/injection attempt
result = engine_spy.place_order("BTC/USDT", "buy", 0.001, "market", 50000.0)
check("place_order() under dry_run=True returns a simulated fill",
      result.is_dry_run is True and result.success is True and result.filled_qty == 0.001)
check("RECORD: the forcibly-attached hostile exchange was never touched (no attribute, no call)",
      hostile.calls == [])


print()
print("=" * 70)
print("7 -- public market-data acquisition still works without credentials")
print("=" * 70)
cfg_fetch = dict(qe.CONFIG)
cfg_fetch["dry_run"] = True
cfg_fetch["market_data_mode"] = "public"
fetcher = qe.DataFetcher(cfg_fetch)
check("DataFetcher constructs successfully with no api_key/api_secret in cfg at all",
      fetcher is not None)
ex_apikey = getattr(fetcher._ex, "apiKey", None) if fetcher._ex else None
check("the underlying ccxt exchange object has no API key configured",
      not ex_apikey)


print()
print("=" * 70)
print("8 -- hostile /api/start payloads: the EFFECTIVE configuration is paper, end to end")
print("=" * 70)
import app as _app_mod  # noqa: E402
import multi_symbol as _ms  # noqa: E402

for _v in ("QUANTEX_ALLOW_LIVE_TRADING", "QUANTEX_API_TOKEN"):
    os.environ.pop(_v, None)
check("(precondition) the live-trading environment variables are unset here",
      "QUANTEX_ALLOW_LIVE_TRADING" not in os.environ and "QUANTEX_API_TOKEN" not in os.environ)

_orig_start = _ms.MultiSymbolScanner.start
_ms.MultiSymbolScanner.start = lambda self: None   # no background threads / network: we test the
                                                    # configuration the route builds, synchronously
# (payload, expected outcome): "paper" = accepted but forced to paper; "reject" = refused with HTTP 400.
attacks = [
    ({"dry_run": False, "testnet": False, "live": True, "api_key": "fake", "api_secret": "fake"}, "paper"),
    ({"dry_run": False, "testnet": True}, "paper"),
    ({"dry_run": "false"}, "paper"),
    ({"dry_run": 0}, "paper"),
    ({"execution_backend": "exchange", "dry_run": False}, "paper"),
    ({"market_data_mode": "live", "execution_backend": "exchange"}, "reject"),
]
try:
    client = _app_mod.app.test_client()
    for i, (payload, expected) in enumerate(attacks):
        payload = {**payload, "watchlist": ["BTC/USDT"]}
        before = _app_mod.SCANNER
        resp = client.post("/api/start", json=payload)
        body = resp.get_json() or {}
        tag = f"attack {i} {sorted(k for k in payload if k != 'watchlist')}"
        if expected == "reject":
            check(f"{tag}: refused outright (HTTP 400 naming market_data_mode)",
                  resp.status_code == 400 and "market_data_mode" in str(body.get("error", "")))
            check(f"{tag}: no scanner was created or replaced", _app_mod.SCANNER is before)
            continue
        check(f"{tag}: route accepted the request (HTTP 200)", resp.status_code == 200)
        check(f"{tag}: response reports dry_run=True, testnet=False, public data, paper backend",
              body.get("dry_run") is True and body.get("testnet") is False
              and body.get("market_data_mode") == "public" and body.get("execution_backend") == "paper")
        sc = _app_mod.SCANNER
        sym_cfg = _ms.build_symbol_cfg(sc.base_cfg, "BTC/USDT", sc.timeframe, body["max_risk_per_trade_pct"])
        try:
            eng = qe.ExecutionEngine(sym_cfg)    # raises PaperOnlyReleaseError if dry_run were False
            engine_ok = eng.dry_run is True and eng._ex is None
        except qe.PaperOnlyReleaseError:
            engine_ok = False
        check(f"{tag}: the config the scanner hands each worker builds a real ExecutionEngine "
              f"that is paper-only with no exchange client", engine_ok)
        check(f"{tag}: no API credentials reached the worker config",
              not sym_cfg.get("api_key") and not sym_cfg.get("api_secret"))
finally:
    _ms.MultiSymbolScanner.start = _orig_start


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
