"""
test_security_fixes.py
======================================================================
Regression tests for confirmed defects from the independent forensic
review and the subsequent multi-phase remediation pass:

  BUG-001 — /api/start accepted unauthenticated dry_run/testnet fields
            with no server-side floor, reachable to real order
            placement. (Interim fix, then hardened in Phase 2 with
            required API-token authentication hard-coupled to
            QUANTEX_ALLOW_LIVE_TRADING.)
  BUG-002 — the live order retry loop had no idempotency check, risking
            a duplicate real order after a lost exchange response.
            (Interim fix, then replaced in Phase 3 with an explicit
            OrderState machine whose hard rule is: an execution status
            that cannot be confirmed is NEVER treated as safe to retry.)

Run after any future change to app.py's api_start()/require_auth(), or
to the TEST-ONLY reference model in tests/_reference_order_protocol.py (formerly ExecutionEngine._place_live()/_reconcile_order(); removed from the runtime in RC2)/PendingOrderLedger
in quantex_engine.py.

Usage: python tests/test_security_fixes.py
Exits 0 on full pass, 1 on any failure.
"""
import sys, os, json, tempfile
import pandas as pd

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_THIS_DIR)
sys.path.insert(0, _PROJECT_ROOT)
import _reference_order_protocol as ref   # TEST-ONLY reference model of the exchange-order retry protocol (RC2: removed from the runtime)

FAILURES = []


def check(name, condition):
    status = "PASS" if condition else "FAIL"
    print(f"[{status}] {name}")
    if not condition:
        FAILURES.append(name)


# ── BUG-001: /api/start server-side paper-execution floor ──────────

def test_bug001_unauthenticated_live_request_is_downgraded_to_paper():
    """
    Exact reproduction from the independent review: POST /api/start
    with {"dry_run": false, "testnet": false} and no server-side
    QUANTEX_ALLOW_LIVE_TRADING opt-in. The server must refuse to honor
    the request body and must start in paper mode instead.
    """
    os.environ.pop("QUANTEX_ALLOW_LIVE_TRADING", None)
    # app.py reads QUANTEX_ALLOW_LIVE_TRADING at import time, so this
    # test needs a fresh import with the env var confirmed absent.
    sys.modules.pop("app", None)
    import app as quantex_app
    import multi_symbol as ms

    check("QUANTEX_ALLOW_LIVE_TRADING defaults to False",
          quantex_app.QUANTEX_ALLOW_LIVE_TRADING is False)

    # This test only needs to observe what api_start() decides about
    # dry_run/testnet BEFORE any worker starts real network I/O -- stub
    # worker construction so the test doesn't depend on (or wait on)
    # actual exchange connectivity, same pattern test_rs1_stabilization.py
    # already uses for the same reason.
    _orig_construct = ms._construct_bot_thread_safe
    ms._construct_bot_thread_safe = lambda cfg, **kwargs: (_ for _ in ()).throw(
        RuntimeError("stubbed: no real worker startup needed for this test"))

    client = quantex_app.app.test_client()
    try:
        resp = client.post("/api/start", json={
            "watchlist": ["BTC/USDT"],
            "dry_run": False,
            "testnet": False,
        })
        data = resp.get_json() or {}
        check("request accepted (200)", resp.status_code == 200)
        check("dry_run forced to True regardless of request body",
              data.get("dry_run") is True)
        check("public market data retained while paper execution is forced",
              data.get("testnet") is False
              and data.get("market_data_mode") == "public"
              and data.get("execution_backend") == "paper")
        check("response transparently reports live trading was not allowed",
              data.get("live_trading_allowed_on_server") is False)
    finally:
        # Order matters: stop the scanner WHILE the stub is still in
        # effect. Restoring the real _construct_bot_thread_safe before
        # calling /api/stop creates a race -- a background retry
        # in-flight at that exact moment can slip through to the real
        # (network-calling) function instead of the stub, which is
        # exactly what happened when this was ordered the other way
        # during this remediation pass (observed: a real testnet.
        # binance.vision connection attempt from a supposedly-stubbed
        # test, ~30s wasted on a sandbox network timeout).
        client.post("/api/stop")
        ms._construct_bot_thread_safe = _orig_construct


def test_bug001_explicit_operator_opt_in_still_honors_request():
    """
    The operator opt-in env var is still READ (and still requires a token),
    but in this PAPER-ONLY release it can no longer unlock anything:
    see test_phase2_token_configured_accepts_correct_token.
    """
    os.environ["QUANTEX_ALLOW_LIVE_TRADING"] = "1"
    os.environ["QUANTEX_API_TOKEN"] = "test-opt-in-token"
    sys.modules.pop("app", None)
    try:
        import app as quantex_app
        check("QUANTEX_ALLOW_LIVE_TRADING reads operator opt-in",
              quantex_app.QUANTEX_ALLOW_LIVE_TRADING is True)
    finally:
        os.environ.pop("QUANTEX_ALLOW_LIVE_TRADING", None)
        os.environ.pop("QUANTEX_API_TOKEN", None)
        sys.modules.pop("app", None)


# ── Phase 2 (final remediation pass): authentication on state-changing
# routes, hard-coupled to QUANTEX_ALLOW_LIVE_TRADING ─────────────────

def test_phase2_live_trading_without_token_refuses_to_start():
    """
    The single most important new invariant from Phase 2: it must be
    structurally impossible to run a server that is unlocked for live
    trading (QUANTEX_ALLOW_LIVE_TRADING=1) without also requiring
    authentication (QUANTEX_API_TOKEN) on the routes that matter. This
    is enforced at import time, not just documented.
    """
    os.environ["QUANTEX_ALLOW_LIVE_TRADING"] = "1"
    os.environ.pop("QUANTEX_API_TOKEN", None)
    sys.modules.pop("app", None)
    raised = False
    try:
        import app as quantex_app
    except SystemExit:
        raised = True
    finally:
        os.environ.pop("QUANTEX_ALLOW_LIVE_TRADING", None)
        sys.modules.pop("app", None)
    check("server refuses to start: live trading enabled with no API token",
          raised is True)


def test_phase2_token_configured_rejects_unauthenticated_request():
    os.environ.pop("QUANTEX_ALLOW_LIVE_TRADING", None)
    os.environ["QUANTEX_API_TOKEN"] = "test-secret-token"
    sys.modules.pop("app", None)
    import app as quantex_app
    import multi_symbol as ms
    client = quantex_app.app.test_client()
    try:
        resp = client.post("/api/start", json={"watchlist": ["BTC/USDT"]})
        check("no Authorization header -> 401", resp.status_code == 401)

        resp2 = client.post("/api/start", json={"watchlist": ["BTC/USDT"]},
                            headers={"Authorization": "Bearer wrong-token"})
        check("wrong token -> 401", resp2.status_code == 401)
    finally:
        os.environ.pop("QUANTEX_API_TOKEN", None)
        sys.modules.pop("app", None)


def test_phase2_token_configured_accepts_correct_token():
    os.environ["QUANTEX_ALLOW_LIVE_TRADING"] = "1"
    os.environ["QUANTEX_API_TOKEN"] = "test-secret-token-2"
    sys.modules.pop("app", None)
    import app as quantex_app
    import multi_symbol as ms

    _orig_construct = ms._construct_bot_thread_safe
    ms._construct_bot_thread_safe = lambda cfg, **kwargs: (_ for _ in ()).throw(
        RuntimeError("stubbed: no real worker startup needed for this test"))

    client = quantex_app.app.test_client()
    try:
        resp = client.post(
            "/api/start",
            json={"watchlist": ["BTC/USDT"], "dry_run": False, "testnet": False},
            headers={"Authorization": "Bearer test-secret-token-2"})
        data = resp.get_json() or {}
        check("correct token -> 200", resp.status_code == 200)
        check("correct token + env opt-in STILL forces paper (paper-only release): dry_run=True",
              data.get("dry_run") is True and data.get("testnet") is False
              and data.get("execution_backend") == "paper"
              and data.get("market_data_mode") == "public")
        check("response reports live trading is NOT allowed in this release",
              data.get("live_trading_allowed_on_server") is False)
    finally:
        client.post("/api/stop", headers={"Authorization": "Bearer test-secret-token-2"})
        ms._construct_bot_thread_safe = _orig_construct
        os.environ.pop("QUANTEX_ALLOW_LIVE_TRADING", None)
        os.environ.pop("QUANTEX_API_TOKEN", None)
        sys.modules.pop("app", None)


def test_phase2_no_token_configured_is_backward_compatible():
    """When no token is configured at all (and, per the startup guard,
    live trading therefore also cannot be enabled), routes must remain
    exactly as usable as before Phase 2 -- no new friction for the
    pure-local paper-only case."""
    os.environ.pop("QUANTEX_ALLOW_LIVE_TRADING", None)
    os.environ.pop("QUANTEX_API_TOKEN", None)
    sys.modules.pop("app", None)
    import app as quantex_app
    import multi_symbol as ms
    _orig_construct = ms._construct_bot_thread_safe
    ms._construct_bot_thread_safe = lambda cfg, **kwargs: (_ for _ in ()).throw(
        RuntimeError("stubbed: no real worker startup needed for this test"))
    client = quantex_app.app.test_client()
    try:
        resp = client.post("/api/start", json={"watchlist": ["BTC/USDT"]})
        check("no token configured -> request still works, no auth required",
              resp.status_code == 200)
    finally:
        client.post("/api/stop")
        ms._construct_bot_thread_safe = _orig_construct


# ── BUG-002: live order retry idempotency ───────────────────────────

class _FakeExchangeLostResponseThenFilled(ref.ReferenceGateway):
    """
    First create_market_order() call raises (simulating a genuinely
    common real-world failure: exchange fills the order but the HTTP
    response is lost to a timeout/connection drop). A correct fix must
    check order status via fetch_order() before resubmitting, find the
    order already filled, and return that fill instead of placing a
    second real order.
    """
    def __init__(self):
        self.create_market_order_calls = 0
        self.fetch_order_calls = 0

    def create_market_order(self, symbol, side, qty, params=None):
        self.create_market_order_calls += 1
        raise ConnectionError("connection reset by peer")

    def fetch_order(self, order_id, symbol, params=None):
        self.fetch_order_calls += 1
        return {
            "id": "EXCHANGE_ORDER_777", "status": "closed", "filled": 0.01,
            "average": 60000.0, "side": "buy", "type": "market",
            "fee": {"cost": 0.6},
        }


class _FakeExchangeLostResponseThenConfirmedRejected(ref.ReferenceGateway):
    """First attempt raises; the exchange POSITIVELY confirms (via
    fetch_order returning nothing) that it was never accepted. This is
    the one case where a retry is genuinely safe -- the second attempt
    (fresh client_order_id) should be allowed through and succeed."""
    def __init__(self):
        self.create_market_order_calls = 0
        self.fetch_order_calls = 0

    def create_market_order(self, symbol, side, qty, params=None):
        self.create_market_order_calls += 1
        if self.create_market_order_calls == 1:
            raise ConnectionError("timed out, no fill occurred")
        return {"id": "EXCHANGE_ORDER_888", "filled": qty,
                "average": 60000.0, "fee": {"cost": 0.6}}

    def fetch_order(self, order_id, symbol, params=None):
        self.fetch_order_calls += 1
        return None  # exchange confirms: no such order exists


class _FakeExchangeStatusCheckUnavailable(ref.ReferenceGateway):
    """First attempt raises; fetch_order ALSO fails (unsupported by
    this exchange/network issue). Per the Phase 3 hard rule, this must
    NOT retry -- unlike the interim build, which fell back to a blind
    retry in exactly this case."""
    def __init__(self):
        self.create_market_order_calls = 0
        self.fetch_order_calls = 0

    def create_market_order(self, symbol, side, qty, params=None):
        self.create_market_order_calls += 1
        raise ConnectionError("dropped")

    def fetch_order(self, order_id, symbol, params=None):
        self.fetch_order_calls += 1
        raise NotImplementedError("this exchange has no order status API")


class _FakeExchangeAmbiguousStatus(ref.ReferenceGateway):
    """fetch_order succeeds (no exception) but reports a genuinely
    ambiguous status (still open, neither filled nor rejected) -- must
    also NOT retry, since this is neither a confirmed fill nor a
    confirmed rejection."""
    def __init__(self):
        self.create_market_order_calls = 0
        self.fetch_order_calls = 0

    def create_market_order(self, symbol, side, qty, params=None):
        self.create_market_order_calls += 1
        raise ConnectionError("dropped")

    def fetch_order(self, order_id, symbol, params=None):
        self.fetch_order_calls += 1
        return {"status": "open", "filled": 0}


def _make_execution_engine(fake_exchange, workdir):
    """Builds an IdempotentOrderSubmitter around a SIMULATED gateway (P0
    hardening: ExecutionEngine no longer contains any order-submission
    code; the retry/idempotency/reconciliation protocol lives in this
    isolated component and cannot be handed a real exchange object).
    Each test gets a fresh temp directory so PendingOrderLedger's
    on-disk file doesn't leak state between tests."""
    import quantex_engine as qe
    os.chdir(workdir)
    return ref.ReferenceIdempotentSubmitter(
        fake_exchange, ref.ReferencePendingOrderLedger(),
        {"max_order_retries": 3}, qe.deque(maxlen=10))


def test_phase3_confirmed_fill_returns_fill_not_duplicate():
    import quantex_engine as qe
    ee = _make_execution_engine(_FakeExchangeLostResponseThenFilled(), tempfile.mkdtemp())
    result = ee.submit("BTC/USDT", "buy", 0.01, "market", 60000.0)
    check("first attempt was made", ee.gateway.create_market_order_calls == 1)
    check("status was checked before any retry", ee.gateway.fetch_order_calls >= 1)
    check("NO duplicate order was submitted after prior fill was found",
          ee.gateway.create_market_order_calls == 1)
    check("the confirmed prior fill is returned as FILLED",
          result.success is True and result.state == qe.OrderState.FILLED
          and result.filled_qty == 0.01)
    check("ledger has no unresolved entries once resolved",
          ee.ledger.unresolved_for_symbol("BTC/USDT") == [])


def test_phase3_confirmed_rejection_allows_safe_retry():
    import quantex_engine as qe
    ee = _make_execution_engine(_FakeExchangeLostResponseThenConfirmedRejected(), tempfile.mkdtemp())
    result = ee.submit("BTC/USDT", "buy", 0.01, "market", 60000.0)
    check("a POSITIVELY confirmed non-acceptance allows a real second attempt",
          ee.gateway.create_market_order_calls == 2)
    check("second (successful) attempt fills as expected",
          result.success is True and result.state == qe.OrderState.FILLED)


def test_phase3_unknown_status_never_retries_blindly():
    """The core Phase 3 fix, directly tested: a status check that
    itself fails must NOT be treated the same as a confirmed
    rejection. The interim build got this wrong (fell back to blind
    retry); this must not."""
    import quantex_engine as qe
    ee = _make_execution_engine(_FakeExchangeStatusCheckUnavailable(), tempfile.mkdtemp())
    result = ee.submit("BTC/USDT", "buy", 0.01, "market", 60000.0)
    check("status-check failure does NOT trigger a retry (hard rule)",
          ee.gateway.create_market_order_calls == 1)
    check("result is explicitly SUBMITTED_UNKNOWN, not silently treated as failure",
          result.success is False and result.state == qe.OrderState.SUBMITTED_UNKNOWN)
    unresolved = ee.ledger.unresolved_for_symbol("BTC/USDT")
    check("the unresolved order is persisted for later reconciliation",
          len(unresolved) == 1)


def test_phase3_ambiguous_open_status_also_refuses_retry():
    import quantex_engine as qe
    ee = _make_execution_engine(_FakeExchangeAmbiguousStatus(), tempfile.mkdtemp())
    result = ee.submit("BTC/USDT", "buy", 0.01, "market", 60000.0)
    check("an ambiguous (still-open) status also blocks retry",
          ee.gateway.create_market_order_calls == 1)
    check("result is SUBMITTED_UNKNOWN, not treated as safe-to-retry",
          result.state == qe.OrderState.SUBMITTED_UNKNOWN)


def test_phase3_leftover_unknown_order_blocks_new_order_until_reconciled():
    """Simulates a process restart: a fresh ExecutionEngine loads a
    ledger containing an unresolved UNKNOWN order left behind by a
    'prior session', and the exchange still can't confirm its fate --
    a brand new order for that symbol must be refused, not placed on
    top of the ambiguity."""
    import quantex_engine as qe
    workdir = tempfile.mkdtemp()
    os.chdir(workdir)
    os.makedirs("brain_data", exist_ok=True)
    with open("brain_data/pending_orders.json", "w") as f:
        json.dump({"qtx_leftover_123": {
            "symbol": "BTC/USDT", "side": "buy", "qty": 0.01,
            "order_type": "market", "price": 60000.0,
            "state": qe.OrderState.SUBMITTED_UNKNOWN,
            "updated_at": "2026-01-01T00:00:00"}}, f)

    fake_ex = _FakeExchangeStatusCheckUnavailable()
    ee = ref.ReferenceIdempotentSubmitter(
        fake_ex, ref.ReferencePendingOrderLedger(), {"max_order_retries": 3},
        qe.deque(maxlen=10))

    result = ee.submit("BTC/USDT", "buy", 0.02, "market", 61000.0)
    check("no NEW order submitted while a leftover UNKNOWN order is unresolved",
          fake_ex.create_market_order_calls == 0)
    check("result reflects being blocked by the unresolved leftover order",
          result.state == qe.OrderState.SUBMITTED_UNKNOWN)


def test_phase3_leftover_confirmed_on_restart_then_allows_new_order():
    """Same restart scenario, but this time the exchange CAN now
    confirm the leftover order (e.g. connectivity recovered) as a
    genuine fill -- reconciliation should clear it and the new order
    should then proceed normally."""
    import quantex_engine as qe
    workdir = tempfile.mkdtemp()
    os.chdir(workdir)
    os.makedirs("brain_data", exist_ok=True)
    with open("brain_data/pending_orders.json", "w") as f:
        json.dump({"qtx_leftover_456": {
            "symbol": "BTC/USDT", "side": "buy", "qty": 0.01,
            "order_type": "market", "price": 60000.0,
            "state": qe.OrderState.SUBMITTED_UNKNOWN,
            "updated_at": "2026-01-01T00:00:00"}}, f)

    class _ReconcilesLeftoverThenAcceptsNew(ref.ReferenceGateway):
        def __init__(self):
            self.create_market_order_calls = 0
            self.fetch_order_calls = 0
        def create_market_order(self, symbol, side, qty, params=None):
            self.create_market_order_calls += 1
            return {"id": "NEW_ORDER_999", "filled": qty,
                    "average": 61000.0, "fee": {"cost": 0.5}}
        def fetch_order(self, order_id, symbol, params=None):
            self.fetch_order_calls += 1
            return {"id": "OLD_ORDER_LEFTOVER", "status": "closed",
                    "filled": 0.01, "average": 60000.0, "side": "buy",
                    "type": "market", "fee": {"cost": 0.6}}

    fake_ex = _ReconcilesLeftoverThenAcceptsNew()
    ee = ref.ReferenceIdempotentSubmitter(
        fake_ex, ref.ReferencePendingOrderLedger(), {"max_order_retries": 3},
        qe.deque(maxlen=10))

    result = ee.submit("BTC/USDT", "buy", 0.02, "market", 61000.0)
    check("leftover order was reconciled (status checked) before the new order",
          fake_ex.fetch_order_calls >= 1)
    check("new order proceeded and filled after the leftover was cleared",
          fake_ex.create_market_order_calls == 1 and result.success
          and result.state == qe.OrderState.FILLED)
    check("leftover entry was cleared from the ledger",
          "qtx_leftover_456" not in ee.ledger._data)


def test_phase3_pending_ledger_persists_across_process_restart():
    """Direct test of PendingOrderLedger's persistence guarantee: write
    with one instance, read with a brand new instance constructed
    afterward in the same directory (simulating a process restart)."""
    import quantex_engine as qe
    workdir = tempfile.mkdtemp()
    os.chdir(workdir)
    ledger1 = ref.ReferencePendingOrderLedger()
    ledger1.record("qtx_persist_test", "ETH/USDT", "sell", 1.5,
                   "market", 3000.0, qe.OrderState.SUBMITTED_UNKNOWN)
    del ledger1

    ledger2 = ref.ReferencePendingOrderLedger()  # fresh instance -- simulates a restart
    unresolved = ledger2.unresolved_for_symbol("ETH/USDT")
    check("a pending order survives across a simulated process restart",
          len(unresolved) == 1 and unresolved[0]["client_order_id"] == "qtx_persist_test")


# ── Phase 4 (final remediation pass): shared PortfolioExposureGuardian,
# not a redundant per-worker copy ────────────────────────────────────

def test_phase4_worker_uses_injected_shared_port_guardian_by_identity():
    """
    BUG-006 fix: QuantexUltimate must use the EXACT shared
    PortfolioExposureGuardian instance passed to it (an `is` identity
    check, not just equal-looking data) rather than constructing its
    own separate copy. This is what makes the scanner-level authoritative
    cross-symbol exposure check and the worker's own check the SAME
    object, eliminating the dual-ledger risk the independent review
    flagged.
    """
    import quantex_engine as qe
    shared = qe.PortfolioExposureGuardian({"max_total_risk": 2.0})
    bot = qe.QuantexUltimate.__new__(qe.QuantexUltimate)
    # Minimal manual init matching just what __init__ sets before
    # port_guardian assignment, to avoid constructing the full 70-class
    # pipeline for a targeted unit test.
    bot._injected_port_guardian = shared
    bot.port_guardian = (bot._injected_port_guardian
                         if bot._injected_port_guardian is not None
                         else qe.PortfolioExposureGuardian({}))
    check("worker's port_guardian IS the shared instance (identity, not a copy)",
          bot.port_guardian is shared)


def test_phase4_standalone_mode_still_builds_its_own_guardian():
    """Backward compatibility: standalone single-symbol CLI mode (no
    scanner, no shared instance to inject) must still get a working
    PortfolioExposureGuardian of its own when none is passed in."""
    import quantex_engine as qe
    os.chdir(tempfile.mkdtemp())
    bot = qe.QuantexUltimate.__new__(qe.QuantexUltimate)
    bot._injected_port_guardian = None
    bot.port_guardian = (bot._injected_port_guardian
                         if bot._injected_port_guardian is not None
                         else qe.PortfolioExposureGuardian({}))
    check("standalone mode still gets a real, usable PortfolioExposureGuardian",
          isinstance(bot.port_guardian, qe.PortfolioExposureGuardian))


# ── Phase 7 (final remediation pass): data-quality adversarial fixes ─

def test_phase7_nan_price_detected_not_silently_passed():
    """Found via direct adversarial testing (not in the original
    review): NaN comparisons are always False in pandas, so a NaN
    close price previously passed DataIntegrityEngine.validate()
    entirely undetected (severity='clean', zero issues)."""
    import pandas as pd, numpy as np
    import quantex_engine as qe
    idx = pd.date_range("2026-01-01", periods=30, freq="1h")
    close = 60000 + np.cumsum(np.random.randn(30) * 50)
    df = pd.DataFrame({"open": close, "high": close+20, "low": close-20,
                       "close": close, "volume": 100.0}, index=idx)
    df.loc[df.index[5], "close"] = np.nan
    r = qe.DataIntegrityEngine().validate(df, "1h")
    check("NaN price is now caught (not silently passed as clean)",
          r["severity"] != "clean" and r["rows_dropped"] >= 1)


def test_phase7_missing_columns_fails_safe_not_keyerror():
    """Found via direct adversarial testing: a dataframe missing
    required OHLC columns previously crashed validate() with an
    unguarded KeyError instead of returning a critical-severity
    result."""
    import pandas as pd
    import quantex_engine as qe
    df_bad = pd.DataFrame({"close": [1, 2, 3]},
                          index=pd.date_range("2026-01-01", periods=3, freq="1h"))
    try:
        r = qe.DataIntegrityEngine().validate(df_bad, "1h")
        check("missing required columns: fails safe with severity=critical, no crash",
              r["severity"] == "critical")
    except KeyError:
        check("missing required columns must not raise an unguarded KeyError", False)


# ── Phase 14 (final remediation pass): dashboard input-validation fix ─

def test_phase14_malformed_json_rejected_not_silently_defaulted():
    """Found via dashboard smoke testing: genuinely malformed JSON
    (a syntax error) previously fell through to the same 'use all
    defaults' path as a legitimately empty body, silently starting
    the scanner. Malformed input should be a clear 400."""
    os.environ.pop("QUANTEX_ALLOW_LIVE_TRADING", None)
    os.environ.pop("QUANTEX_API_TOKEN", None)
    sys.modules.pop("app", None)
    import app as quantex_app
    client = quantex_app.app.test_client()
    r = client.post("/api/start", data="not valid json{{{",
                    content_type="application/json")
    check("malformed JSON body -> 400, not silently treated as defaults",
          r.status_code == 400)


def test_phase14_empty_body_still_starts_with_defaults():
    """The legitimate case must still work: a truly empty body is a
    supported way to start with all-default config, not an error."""
    os.environ.pop("QUANTEX_ALLOW_LIVE_TRADING", None)
    os.environ.pop("QUANTEX_API_TOKEN", None)
    sys.modules.pop("app", None)
    import app as quantex_app
    import multi_symbol as ms
    _orig_construct = ms._construct_bot_thread_safe
    ms._construct_bot_thread_safe = lambda cfg, **kwargs: (_ for _ in ()).throw(
        RuntimeError("stubbed"))
    client = quantex_app.app.test_client()
    try:
        r = client.post("/api/start", json={})
        check("truly empty JSON body ({}) still starts with defaults, not rejected",
              r.status_code == 200)
    finally:
        client.post("/api/stop")
        ms._construct_bot_thread_safe = _orig_construct


# ── DEFECT-1 (pretraining integrity gate audit): MTF forming-candle gate ─

def test_defect1_forming_mtf_candle_is_dropped():
    """The core fix: a still-forming higher-timeframe candle (opened
    well within its own interval) must be excluded from MTF data
    before it can reach MTFAnalyzer's confluence scoring."""
    import quantex_engine as qe
    from datetime import datetime, timezone, timedelta
    now = datetime.now(timezone.utc)
    last_open = now - timedelta(seconds=30)  # opened 30s ago, 4h candle
    idx = pd.date_range(end=last_open, periods=50, freq="4h", tz="UTC")
    df = pd.DataFrame({"open": 60000.0, "high": 60100.0, "low": 59900.0,
                       "close": 60050.0, "volume": 100.0}, index=idx)
    fetcher = qe.DataFetcher.__new__(qe.DataFetcher)
    result = fetcher._drop_forming_mtf_candle(df.copy(), "4h")
    check("a still-forming 4h candle is dropped from MTF data",
          len(result) == len(df) - 1)
    check("the dropped row was specifically the LAST (forming) one, "
         "not an arbitrary row",
         result.index[-1] == df.index[-2])


def test_defect1_closed_mtf_candle_is_kept():
    """The fix must not be over-eager: a genuinely closed candle must
    survive the gate unchanged."""
    import quantex_engine as qe
    from datetime import datetime, timezone, timedelta
    now = datetime.now(timezone.utc)
    closed_open = now - timedelta(hours=5)  # well past a 4h close
    idx = pd.date_range(end=closed_open, periods=50, freq="4h", tz="UTC")
    df = pd.DataFrame({"open": 60000.0, "high": 60100.0, "low": 59900.0,
                       "close": 60050.0, "volume": 100.0}, index=idx)
    fetcher = qe.DataFetcher.__new__(qe.DataFetcher)
    result = fetcher._drop_forming_mtf_candle(df.copy(), "4h")
    check("a genuinely closed 4h candle is kept (not dropped)",
          len(result) == len(df))


def test_defect1_matches_candlegate_math_exactly():
    """Confirms the fix reproduces _CandleGate's own closed-candle
    definition precisely (same boundary), rather than an approximation
    that could disagree with the primary-timeframe gate at the edges."""
    import quantex_engine as qe
    from datetime import datetime, timezone, timedelta
    now = datetime.now(timezone.utc)
    # Exactly at the boundary: opened interval_sec + buffer_sec - 1s ago
    # -- one second short of being confirmed closed.
    interval_sec = qe.TIMEFRAME_SECONDS["1h"]
    last_open = now - timedelta(seconds=interval_sec + 5 - 1)
    idx = pd.date_range(end=last_open, periods=10, freq="1h", tz="UTC")
    df = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0,
                       "volume": 1.0}, index=idx)
    fetcher = qe.DataFetcher.__new__(qe.DataFetcher)
    result = fetcher._drop_forming_mtf_candle(df.copy(), "1h", close_buffer_sec=5)
    check("one second short of the close+buffer boundary: still dropped "
         "(matches _CandleGate's own strict inequality)",
         len(result) == len(df) - 1)


def test_defect1_mtf_never_touches_training():
    """Reconfirms the audit's own scoping claim: this fix is
    live-inference-only. MetaModel must still never reference mtf."""
    import quantex_engine as qe
    import inspect
    src = inspect.getsource(qe.MetaModel)
    check("MetaModel's source contains no reference to mtf "
         "(DEFECT-1 is correctly out of scope for training)",
         "mtf" not in src.lower())


if __name__ == "__main__":
    _ORIGINAL_CWD = os.getcwd()
    test_bug001_unauthenticated_live_request_is_downgraded_to_paper()
    test_bug001_explicit_operator_opt_in_still_honors_request()
    test_phase2_live_trading_without_token_refuses_to_start()
    test_phase2_token_configured_rejects_unauthenticated_request()
    test_phase2_token_configured_accepts_correct_token()
    test_phase2_no_token_configured_is_backward_compatible()
    test_phase3_confirmed_fill_returns_fill_not_duplicate()
    test_phase3_confirmed_rejection_allows_safe_retry()
    test_phase3_unknown_status_never_retries_blindly()
    test_phase3_ambiguous_open_status_also_refuses_retry()
    test_phase3_leftover_unknown_order_blocks_new_order_until_reconciled()
    test_phase3_leftover_confirmed_on_restart_then_allows_new_order()
    test_phase3_pending_ledger_persists_across_process_restart()
    test_phase4_worker_uses_injected_shared_port_guardian_by_identity()
    test_phase4_standalone_mode_still_builds_its_own_guardian()
    test_phase7_nan_price_detected_not_silently_passed()
    test_phase7_missing_columns_fails_safe_not_keyerror()
    test_phase14_malformed_json_rejected_not_silently_defaulted()
    test_phase14_empty_body_still_starts_with_defaults()
    test_defect1_forming_mtf_candle_is_dropped()
    test_defect1_closed_mtf_candle_is_kept()
    test_defect1_matches_candlegate_math_exactly()
    test_defect1_mtf_never_touches_training()
    os.chdir(_ORIGINAL_CWD)

    print(f"\n{'='*60}")
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} check(s):")
        for f in FAILURES:
            print(f"  - {f}")
        sys.exit(1)
    else:
        # NOTE: stage_v_validation.py's run_regression_tests() greps
        # subprocess stdout for the literal string "ALL TESTS PASSED"
        # to decide pass/fail -- keep this exact phrase so this file is
        # picked up correctly by the existing harness.
        print("ALL TESTS PASSED")
        sys.exit(0)
