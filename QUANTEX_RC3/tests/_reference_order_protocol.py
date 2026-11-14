"""
_reference_order_protocol.py  --  TEST-ONLY. NOT part of the QUANTEX runtime.
======================================================================
Reference model of an exchange-order retry / idempotency / reconciliation
state machine (rule: UNKNOWN EXECUTION STATE = NO BLIND RETRY), preserved
from the pre-RC2 ExecutionEngine._place_live/_reconcile_order so that its
semantics stay specified and tested.

RC2 (audit F-01): this code was REMOVED from quantex_engine.py. The paper-
only application has no exchange-order transport, so there is no lost-
response or unknown-fate scenario in production; shipping a generic
"submit through whatever gateway object you pass" helper in the runtime
module was the defect. Here it only ever talks to test doubles.

No runtime module may import this file (enforced by
tests/test_paper_only_boundary_p0.py, which scans every runtime import).
"""
import json
import os
import threading
import time
import uuid
from collections import deque
from dataclasses import asdict
from datetime import datetime
from typing import Optional

from quantex_engine import OrderResult, OrderState, log


class ReferencePendingOrderLedger:
    """
    Disk-persisted record of every order attempt whose exchange-side
    fate is not yet fully confirmed, keyed by client_order_id. Exists
    specifically so a process restart while an order is
    SUBMITTED_UNKNOWN does not lose track of it -- on the next attempt
    for the same symbol, any leftover UNKNOWN entries are surfaced and
    reconciliation is attempted before any new order is allowed to go
    out, rather than the ledger (and the ambiguity) silently vanishing
    with the old process.

    Storage: brain_data/pending_orders.json, following the same
    relative-path-under-symbol-workdir convention every other
    persisted-state class in this file already uses (ExperienceMemory,
    AccountStateStore, CooldownManager, etc.) -- when running under
    multi_symbol.py's symbol_workdir() context this correctly lands
    each symbol's pending orders in that symbol's own directory.
    """
    _PATH = "brain_data/pending_orders.json"

    def __init__(self):
        os.makedirs("brain_data", exist_ok=True)
        self._lock = threading.RLock()
        self._data: dict = self._load()

    def _load(self) -> dict:
        if os.path.exists(self._PATH):
            try:
                with open(self._PATH) as f:
                    return json.load(f)
            except Exception as exc:
                log.warning(f"ReferencePendingOrderLedger: failed to load {self._PATH}, "
                           f"starting empty ({exc})")
        return {}

    def _save(self):
        try:
            tmp = self._PATH + ".tmp"
            with open(tmp, "w") as f:
                json.dump(self._data, f, indent=2, default=str)
            os.replace(tmp, self._PATH)
        except OSError as exc:
            log.error(f"ReferencePendingOrderLedger: failed to persist {self._PATH}: {exc}")

    def record(self, client_order_id: str, symbol: str, side: str,
              qty: float, otype: str, price: float, state: str):
        with self._lock:
            self._data[client_order_id] = {
                "symbol": symbol, "side": side, "qty": qty,
                "order_type": otype, "price": price, "state": state,
                "updated_at": datetime.utcnow().isoformat(),
            }
            self._save()

    def update_state(self, client_order_id: str, state: str, **extra):
        with self._lock:
            if client_order_id in self._data:
                self._data[client_order_id]["state"] = state
                self._data[client_order_id]["updated_at"] = datetime.utcnow().isoformat()
                self._data[client_order_id].update(extra)
                self._save()

    def resolve(self, client_order_id: str):
        """Remove an order from the ledger once its fate is fully
        confirmed (FILLED, REJECTED, CANCELLED, or FAILED_CONFIRMED) --
        only terminal states should ever be resolved away."""
        with self._lock:
            self._data.pop(client_order_id, None)
            self._save()

    def unresolved_for_symbol(self, symbol: str) -> list:
        with self._lock:
            return [
                {"client_order_id": k, **v}
                for k, v in self._data.items()
                if v.get("symbol") == symbol
                and v.get("state") in (OrderState.SUBMITTED_UNKNOWN, OrderState.SUBMITTING)
            ]


class ReferenceGateway:
    """
    PAPER-ONLY RELEASE (P0 hardening). Marker base class for an in-memory,
    SIMULATED order gateway. It exists so the order retry / idempotency /
    reconciliation protocol (ReferenceIdempotentSubmitter below) can keep being
    tested and preserved WITHOUT any code path in this release being able
    to reach a real exchange. A ccxt exchange object is not a
    ReferenceGateway, so ReferenceIdempotentSubmitter refuses it.
    Subclasses (test fakes, a future simulator) implement the three
    methods below. Nothing in the paper application constructs one.
    """
    def create_market_order(self, symbol, side, qty, params=None):
        raise NotImplementedError
    def create_limit_order(self, symbol, side, qty, price, params=None):
        raise NotImplementedError
    def fetch_order(self, order_id, symbol, params=None):
        raise NotImplementedError


class ReferenceIdempotentSubmitter:
    """
    The order retry / idempotency / duplicate-protection state machine,
    moved VERBATIM out of ExecutionEngine._place_live/_reconcile_order
    (P0 hardening) so that ExecutionEngine itself contains no
    order-submission code. Hard rule preserved: an order whose fate is
    unknown is NEVER blindly retried.

    It accepts ONLY a ReferenceGateway. ExecutionEngine never
    constructs or references this class (enforced by a static test in
    tests/test_hostile_exchange_spy.py), so the paper application cannot
    reach it, and a real exchange object cannot be passed to it.
    Results are marked is_dry_run=True because nothing here can reach an
    exchange.
    """
    def __init__(self, gateway, ledger, cfg: dict = None, order_log=None):
        self.gateway = gateway
        self.ledger = ledger
        self.cfg = cfg or {}
        self._order_log = order_log if order_log is not None else deque(maxlen=1000)

    def _log_order(self, r: "OrderResult"):
        self._order_log.append(asdict(r))

    def submit(self, symbol:str, side:str, qty:float,
               otype:str, price:float=0) -> OrderResult:
        # Phase 3 (final remediation pass): before doing anything else,
        # check for leftover UNKNOWN orders for this symbol left behind
        # by a prior process (e.g. a crash/restart while an order's
        # exchange-side fate was unresolved). The hard rule is UNKNOWN
        # EXECUTION STATE = NO BLIND RETRY, so a new order for this
        # symbol must not go out while an older one's fate is still
        # unconfirmed -- that would make reconciliation even harder and
        # could itself become a duplicate if the old one turns out to
        # have filled.
        for entry in self.ledger.unresolved_for_symbol(symbol):
            coid = entry["client_order_id"]
            log.warning(f"ExecutionEngine: found unresolved order from a "
                       f"prior session: client_order_id={coid} "
                       f"symbol={symbol} state={entry.get('state')} -- "
                       f"attempting reconciliation before any new order "
                       f"for this symbol.")
            resolved = self._reconcile_order(symbol, coid)
            if resolved is None:
                return OrderResult(
                    success=False, client_order_id=coid,
                    state=OrderState.SUBMITTED_UNKNOWN, symbol=symbol,
                    side=side, order_type=otype, requested_qty=qty,
                    is_dry_run=True,
                    error=(f"Refusing to place a new order for {symbol}: a "
                          f"prior order (client_order_id={coid}) is still "
                          f"in an unconfirmed state and could not be "
                          f"reconciled. Manual review required before "
                          f"trading this symbol resumes."))
            # resolved is terminal (FILLED or FAILED_CONFIRMED) and the
            # ledger entry is already cleared inside _reconcile_order --
            # fall through and keep checking for any other leftovers.

        client_order_id = f"qtx_{int(time.time()*1000)}_{uuid.uuid4().hex[:8]}"
        self.ledger.record(client_order_id, symbol, side, qty,
                                    otype, price, OrderState.NEW)
        max_retries = self.cfg.get("max_order_retries", 3)

        for attempt in range(1, max_retries + 1):
            self.ledger.update_state(client_order_id, OrderState.SUBMITTING)
            try:
                params = {"clientOrderId": client_order_id}
                if otype == "market":
                    raw = self.gateway.create_market_order(symbol, side, qty, params=params)
                else:
                    raw = self.gateway.create_limit_order(symbol, side, qty, price, params=params)
                filled  = float(raw.get("filled", qty))
                avg_px  = float(raw.get("average", price) or price)
                fee_usd = float(raw.get("fee",{}).get("cost",0) or 0)
                slip    = abs(avg_px - price)/max(price,1)*100 if price else 0
                if filled >= qty * 0.999:
                    state = OrderState.FILLED
                elif filled > 0:
                    # Partial fill on a normal (non-exceptional) response.
                    # Left as a terminal result for this attempt rather
                    # than auto-submitting a follow-up order for the
                    # remainder -- that would need its own careful
                    # idempotency handling and is out of scope for this
                    # pass. Surfaced clearly so the caller/operator can
                    # decide, not silently treated as a full fill.
                    state = OrderState.PARTIALLY_FILLED
                else:
                    state = OrderState.REJECTED
                result = OrderResult(
                    success=(state in (OrderState.FILLED, OrderState.PARTIALLY_FILLED)),
                    order_id=str(raw.get("id","")), client_order_id=client_order_id,
                    state=state, symbol=symbol, side=side, order_type=otype,
                    requested_qty=qty, filled_qty=filled,
                    avg_price=avg_px, fee_usd=fee_usd,
                    slippage_pct=slip, is_dry_run=True, raw=raw)
                self._log_order(result)
                if state == OrderState.FILLED:
                    self.ledger.resolve(client_order_id)
                    log.info(f"ORDER FILLED: {side.upper()} {filled:.6f} {symbol} @ {avg_px:.2f}")
                else:
                    self.ledger.update_state(client_order_id, state, filled_qty=filled)
                    log.warning(f"ORDER {state}: {side.upper()} requested {qty} "
                               f"filled {filled} {symbol} (client_order_id={client_order_id})")
                return result
            except Exception as exc:
                # We do NOT know whether the exchange received this
                # before the response was lost -- that ambiguity is
                # itself a state, not an assumed failure.
                self.ledger.update_state(
                    client_order_id, OrderState.SUBMITTED_UNKNOWN, last_error=str(exc))
                log.warning(f"Order attempt {attempt} for "
                           f"client_order_id={client_order_id}: {exc} -- "
                           f"state is now SUBMITTED_UNKNOWN, reconciling "
                           f"before any retry.")
                resolved = self._reconcile_order(symbol, client_order_id)
                if resolved is not None and resolved.state == OrderState.FILLED:
                    log.warning(f"Reconciliation found client_order_id="
                               f"{client_order_id} WAS filled despite the "
                               f"lost response -- returning that fill, NOT "
                               f"submitting a duplicate order.")
                    self._log_order(resolved)
                    return resolved
                elif resolved is not None:
                    # FAILED_CONFIRMED: exchange positively confirms this
                    # attempt was never accepted -- genuinely safe to
                    # retry with a fresh client_order_id.
                    log.info(f"Reconciliation confirmed client_order_id="
                            f"{client_order_id} was NOT accepted by the "
                            f"exchange -- safe to retry.")
                    if attempt < max_retries:
                        client_order_id = f"qtx_{int(time.time()*1000)}_{uuid.uuid4().hex[:8]}"
                        self.ledger.record(client_order_id, symbol, side,
                                                    qty, otype, price, OrderState.NEW)
                        time.sleep(2**attempt)
                        continue
                    break
                else:
                    # THE HARD RULE: status could not be confirmed either
                    # way. Do not retry -- that would risk exactly the
                    # duplicate-order outcome this whole mechanism exists
                    # to prevent. Leave it SUBMITTED_UNKNOWN in the
                    # persisted ledger for a later reconciliation attempt
                    # (including across a process restart) or manual
                    # operator review.
                    log.error(f"Order attempt {attempt} for "
                             f"client_order_id={client_order_id}: status "
                             f"could not be confirmed (exchange lookup "
                             f"unavailable/unsupported/erroring). Refusing "
                             f"to retry -- this would risk a duplicate "
                             f"order. client_order_id remains in the "
                             f"pending-order ledger.")
                    return OrderResult(
                        success=False, client_order_id=client_order_id,
                        state=OrderState.SUBMITTED_UNKNOWN, symbol=symbol,
                        side=side, order_type=otype, requested_qty=qty,
                        is_dry_run=True,
                        error=(f"Order status unknown after submission "
                              f"error ({exc}); refusing to blindly retry. "
                              f"Manual reconciliation required."))
        self.ledger.update_state(client_order_id, OrderState.FAILED_CONFIRMED)
        self.ledger.resolve(client_order_id)
        return OrderResult(success=False, client_order_id=client_order_id,
                          state=OrderState.FAILED_CONFIRMED, symbol=symbol,
                          side=side, order_type=otype, requested_qty=qty,
                          is_dry_run=True,
                          error="All order attempts failed (confirmed not accepted by exchange)")

    def _reconcile_order(self, symbol: str, client_order_id: str) -> Optional[OrderResult]:
        """
        Attempts to definitively resolve a SUBMITTED_UNKNOWN order's fate.

        Returns:
          - OrderResult(state=FILLED) if the exchange confirms a fill
            (ledger entry resolved/removed).
          - OrderResult(state=FAILED_CONFIRMED) if the exchange positively
            confirms the order does not exist / was rejected / cancelled /
            expired (ledger entry resolved/removed) -- the ONLY case
            where a subsequent retry is permitted.
          - None if the exchange cannot give a definitive answer right
            now (lookup unsupported, network error, timeout, or a status
            that is genuinely still pending/ambiguous) -- the ledger
            entry is left as SUBMITTED_UNKNOWN, untouched, and the hard
            rule applies: no retry.

        This intentionally fails CLOSED (returns None, blocking retry)
        rather than failing OPEN (assuming failure and permitting retry)
        whenever the exchange's answer is anything less than a positive,
        explicit confirmation either way. This is the fix for the
        interim build's residual gap: the interim `_check_prior_fill`
        returned None (→ blind retry permitted by the old code) for
        every non-fill outcome, including "the status check itself
        failed" -- collapsing "confirmed not filled" and "we don't know"
        into the same permissive behavior. Those are now different
        return values with different consequences.
        """
        try:
            order = self.gateway.fetch_order(None, symbol, params={"clientOrderId": client_order_id})
        except Exception as exc:
            log.debug(f"_reconcile_order: status check unavailable/failed "
                     f"for client_order_id={client_order_id} ({exc}) -- "
                     f"remains SUBMITTED_UNKNOWN, no retry permitted.")
            return None
        if not order:
            self.ledger.resolve(client_order_id)
            return OrderResult(success=False, client_order_id=client_order_id,
                              state=OrderState.FAILED_CONFIRMED, symbol=symbol,
                              is_dry_run=True,
                              error="Exchange confirms no such order exists")
        status = str(order.get("status", "")).lower()
        filled = float(order.get("filled", 0) or 0)
        if status in ("closed", "filled") and filled > 0:
            avg_px  = float(order.get("average", 0) or 0)
            fee_usd = float((order.get("fee") or {}).get("cost", 0) or 0)
            result = OrderResult(
                success=True, order_id=str(order.get("id", "")),
                client_order_id=client_order_id, state=OrderState.FILLED,
                symbol=symbol, side=str(order.get("side", "")),
                order_type=str(order.get("type", "market")),
                requested_qty=filled, filled_qty=filled,
                avg_price=avg_px, fee_usd=fee_usd,
                slippage_pct=0.0, is_dry_run=True, raw=order)
            self.ledger.resolve(client_order_id)
            return result
        if status in ("canceled", "cancelled", "rejected", "expired"):
            self.ledger.resolve(client_order_id)
            return OrderResult(success=False, client_order_id=client_order_id,
                              state=OrderState.FAILED_CONFIRMED, symbol=symbol,
                              is_dry_run=True,
                              error=f"Exchange confirms order was not accepted (status={status})")
        # Anything else (e.g. "open" -- genuinely still live on the
        # order book, not yet filled, not rejected) is a real, valid
        # state, just not a RESOLVED one. Leave as UNKNOWN, no retry.
        log.debug(f"_reconcile_order: client_order_id={client_order_id} "
                 f"status='{status}' is neither a confirmed fill nor a "
                 f"confirmed rejection -- remains SUBMITTED_UNKNOWN, no "
                 f"retry permitted.")
        return None
