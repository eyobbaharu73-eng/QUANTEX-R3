"""Focused regression checks for public market data + local paper execution.

This test never contacts an exchange and never places an order.  It verifies
the separation boundary that allows public OHLCV transport without passing
credentials or enabling the exchange sandbox from the paper data client.
"""

import os
import sys

# Make `python tests/test_public_paper_mode.py` work when run directly (the
# harness runs it with the project root on the path; a direct run did not).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import quantex_engine as qe


class _FakeExchange:
    instances = []

    def __init__(self, opts):
        self.opts = dict(opts)
        self.sandbox_enabled = False
        self.__class__.instances.append(self)

    def set_sandbox_mode(self, enabled):
        self.sandbox_enabled = bool(enabled)


def check(label, condition):
    if not condition:
        raise AssertionError(label)
    print(f"[PASS] {label}")


def main():
    original = getattr(qe.ccxt, "kraken", None) if qe.CCXT_OK else None
    if not qe.CCXT_OK:
        raise SystemExit("ccxt is required for this focused regression test")
    qe.ccxt.kraken = _FakeExchange
    try:
        public = qe.DataFetcher({
            "exchange": "kraken",
            "market_data_mode": "public",
            "testnet": False,
            "dry_run": True,
            "api_key": "must-not-be-used",
            "api_secret": "must-not-be-used",
        })
        check("public paper data client constructs", public._ex is not None)
        check("public paper client does not enable sandbox",
              public._ex.sandbox_enabled is False)
        check("public paper client does not receive API credentials",
              "apiKey" not in public._ex.opts and "secret" not in public._ex.opts)

        testnet = qe.DataFetcher({
            "exchange": "kraken",
            "market_data_mode": "testnet",
            "testnet": True,
            "dry_run": True,
        })
        check("explicit testnet mode remains available for compatibility",
              testnet._ex.sandbox_enabled is True)

        check("master configuration defaults to public paper separation",
              qe.CONFIG["market_data_mode"] == "public"
              and qe.CONFIG["execution_backend"] == "paper"
              and qe.CONFIG["dry_run"] is True)
    finally:
        qe.ccxt.kraken = original

    print("RESULT: ALL TESTS PASSED")


if __name__ == "__main__":
    main()