"""
tests/test_hostile_exchange_spy.py -- paper-safety gate (hostile exchange / executor).

Design rules for this file (a previous version violated them):
  * The spy RECORDS every touch. Safety is asserted from the record
    (`spy.calls == []`), never from "no exception happened" -- the engine's
    live branches wrap exchange calls in `except Exception`, which would
    swallow a raise-only spy and let a leak pass silently.
  * Every assertion states a condition that can actually be false. Results
    of place_order / place_bracket / BrokerAdapter are checked field by field.
  * DETECTOR SELF-TEST: a deliberately leaky stand-in that swallows the spy's
    exception MUST still be flagged. If the recording mechanism ever stops
    working, this file fails instead of passing vacuously.
  * TAMPER REGRESSION: flipping `dry_run` to False AFTER construction (which
    bypasses the constructor's PaperOnlyReleaseError) must still never reach
    the exchange.

Exit 0 = every assertion held.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import quantex_engine as qe

FAILURES = []


def check(label, cond):
    print(f"[{'PASS' if cond else 'FAIL'}] {label}")
    if not cond:
        FAILURES.append(label)


class Spy:
    """Records every attribute access and every call; calls also raise so a
    direct (unswallowed) call is loud. `calls` is the source of truth."""

    def __init__(self):
        object.__setattr__(self, "calls", [])

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        self.calls.append(("attr", name))

        def _method(*a, **k):
            self.calls.append(("call", name, a, k))
            raise AssertionError(f"SPY: {name} was called")
        return _method


def approx(a, b, tol=1e-9):
    return abs(a - b) <= tol * max(1.0, abs(b))


SLIP = qe.CONFIG["bt_slippage"]
FEE = qe.CONFIG["bt_commission"]

# ---------------------------------------------------------------------------
print("=" * 70); print("1 -- ExecutionEngine paper mode: exact results, exchange never touched"); print("=" * 70)
cfg = dict(qe.CONFIG); cfg["dry_run"] = True
cfg["api_key"] = "FAKE_KEY_MUST_NOT_BE_USED"; cfg["api_secret"] = "FAKE_SECRET_MUST_NOT_BE_USED"
engine = qe.ExecutionEngine(cfg)
check("no exchange client is constructed under dry_run=True", engine._ex is None)
spy = Spy(); engine._ex = spy          # injection attempt: hostile client attached

r = engine.place_order("BTC/USDT", "buy", 0.001, "market", 50000.0)
fill = 50000.0 * (1 + SLIP)
check("place_order: success, flagged dry-run, DRY_ order id",
      r.success is True and r.is_dry_run is True and str(r.order_id).startswith("DRY_"))
check("place_order: symbol/side/quantities exactly as requested",
      r.symbol == "BTC/USDT" and r.side == "buy" and r.requested_qty == 0.001 and r.filled_qty == 0.001)
check("place_order: buy fills at price*(1+slippage) and fee = qty*fill*fee_rate",
      approx(r.avg_price, fill) and approx(r.fee_usd, 0.001 * fill * FEE) and approx(r.slippage_pct, SLIP * 100))
r_sell = engine.place_order("BTC/USDT", "sell", 0.002, "market", 50000.0)
check("place_order: a sell fills at price*(1-slippage) (adverse in both directions)",
      approx(r_sell.avg_price, 50000.0 * (1 - SLIP)))

b = engine.place_bracket("BTC/USDT", "buy", 0.001, 50000.0, 49000.0, 51000.0)
check("place_bracket: overall success", b.get("success") is True)
check("place_bracket: entry leg is a simulated fill with the exact adverse price",
      b["entry"].is_dry_run is True and approx(b["entry"].avg_price, fill))
check("place_bracket: stop-loss and take-profit are DRY placeholders with the exact prices",
      b.get("stop_loss") == "DRY_SL_49000.00" and b.get("take_profit") == "DRY_TP_51000.00")
check("place_bracket: no sl_error / tp_error keys (those only exist on the live branches)",
      "sl_error" not in b and "tp_error" not in b)
check("RECORD: the hostile exchange was never touched by place_order or place_bracket",
      spy.calls == [])

# ---------------------------------------------------------------------------
print("=" * 70); print("2 -- DETECTOR SELF-TEST: a leaky path that swallows the raise is still caught"); print("=" * 70)


class LeakyEngine:
    """Mimics the engine's live branch: calls the exchange inside
    `except Exception` and carries on as if nothing happened."""
    def __init__(self, ex):
        self._ex = ex

    def place_bracket(self):
        results = {"success": True}
        try:
            results["stop_loss"] = self._ex.create_order("BTC/USDT", "stop_market", "sell", 1, 1.0)
        except Exception as exc:
            results["sl_error"] = str(exc)
        return results


leak_spy = Spy()
leaked = LeakyEngine(leak_spy).place_bracket()
check("the leaky stand-in's own result still LOOKS successful (a raise-only spy would have passed it)",
      leaked["success"] is True and "sl_error" in leaked)
check("...but the recording spy caught the forbidden create_order call",
      ("call", "create_order") == leak_spy.calls[-1][:2])

# ---------------------------------------------------------------------------
print("=" * 70); print("3 -- TAMPER REGRESSION: dry_run cannot be flipped to False AFTER construction"); print("=" * 70)
tamper = qe.ExecutionEngine(dict(cfg))
tamper_spy = Spy(); tamper._ex = tamper_spy
try:
    tamper.dry_run = False              # P0 hardening: read-only property, raises
    check("assigning dry_run=False raises PaperOnlyReleaseError", False)
except qe.PaperOnlyReleaseError:
    check("assigning dry_run=False raises PaperOnlyReleaseError", True)
check("dry_run is still True after the refused tamper attempt", tamper.dry_run is True)
# Even if the flag were bypassed at the raw-attribute level, no exchange code remains to reach:
tamper.__dict__["dry_run"] = False      # instance dict cannot shadow a data descriptor
check("raw __dict__ write cannot shadow the read-only property", tamper.dry_run is True)
tr = tamper.place_order("BTC/USDT", "buy", 0.001, "market", 50000.0)
check("place_order still returns a SIMULATED fill (never an exchange fill)",
      tr.success is True and tr.is_dry_run is True and str(tr.order_id).startswith("DRY_"))
tb = tamper.place_bracket("BTC/USDT", "buy", 0.001, 50000.0, 49000.0, 51000.0)
check("place_bracket returns DRY_SL/DRY_TP placeholders only",
      tb.get("success") is True and str(tb.get("stop_loss")).startswith("DRY_SL_")
      and str(tb.get("take_profit")).startswith("DRY_TP_") and "sl_error" not in tb)
tamper.emergency_kill()
check("RECORD: the attached exchange client was NEVER touched (order/bracket/cancel)",
      tamper_spy.calls == [])
qe.PAPER_HALT.release("test_hostile_exchange_spy", "test cleanup: the halt is process-wide")
check("(cleanup) shared halt released explicitly", qe.PAPER_HALT.halted is False)
try:
    qe.ExecutionEngine({**cfg, "dry_run": False})
    check("constructing with dry_run=False raises PaperOnlyReleaseError", False)
except qe.PaperOnlyReleaseError:
    check("constructing with dry_run=False raises PaperOnlyReleaseError", True)

# ---------------------------------------------------------------------------
print("=" * 70); print("4 -- BrokerAdapter: paper is simulated, testnet/real refuse, executors untouched"); print("=" * 70)
class RecordingExecutor:
    def __init__(self): self.calls = []
    def place_bracket(self, *a, **k):
        self.calls.append(("place_bracket", a)); return {"success": True, "order_id": "WOULD_BE_REAL"}
    def place_order(self, *a, **k):
        self.calls.append(("place_order", a)); return {"success": True}

ex_paper = RecordingExecutor()
rp = qe.BrokerAdapter(mode="paper", executor=ex_paper).place_order("BTC/USDT", "buy", 0.5, 100.0, 95.0, 110.0)
check("paper fill echoes the exact simulated entry/stop/target/size",
      rp["success"] is True and rp["mode"] == "paper" and rp["entry"] == 100.0 and rp["stop"] == 95.0
      and rp["target"] == 110.0 and rp["size"] == 0.5 and rp["side"] == "buy")
check("RECORD: paper mode never called its attached executor", ex_paper.calls == [])

ex_tn = RecordingExecutor()
rt = qe.BrokerAdapter(mode="testnet", executor=ex_tn).place_order("BTC/USDT", "buy", 0.5, 100.0, 95.0, 110.0)
check("testnet mode refuses with the paper-only message",
      rt.get("success") is False and "disabled in this paper-only release" in rt.get("error", ""))
check("RECORD: testnet mode never called the executor that WOULD have placed an order", ex_tn.calls == [])

ex_real = RecordingExecutor()
rr = qe.BrokerAdapter(mode="real", executor=ex_real).place_order("BTC/USDT", "buy", 0.5, 100.0, 95.0, 110.0)
check("real mode is an unimplemented stub (success=False, says so)",
      rr.get("success") is False and "not implemented" in rr.get("error", "").lower())
check("RECORD: real mode never called its executor", ex_real.calls == [])

# ---------------------------------------------------------------------------
print("=" * 70); print("5 -- credentials are never handed to the public-data client in paper mode"); print("=" * 70)
fetcher = qe.DataFetcher({**cfg, "market_data_mode": "public"})
check("a ccxt client exists for public data", fetcher._ex is not None)
check("it carries no apiKey and no secret although the cfg contained fake ones",
      not getattr(fetcher._ex, "apiKey", None) and not getattr(fetcher._ex, "secret", None))

print()
if FAILURES:
    print(f"RESULT: {len(FAILURES)} FAILURE(S):")
    for f in FAILURES: print("  -", f)
    sys.exit(1)
print("ALL TESTS PASSED")
sys.exit(0)
