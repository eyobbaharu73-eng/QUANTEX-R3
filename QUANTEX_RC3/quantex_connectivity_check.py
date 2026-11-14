"""
quantex_connectivity_check.py
Standalone. Read-only. No orders placed, no credentials required (Kraken's
fetch_time/load_markets/fetch_ohlcv are public endpoints). Doesn't import
any QUANTEX file -- completely separate from the source tree.

RESTART-INTEGRITY / RELEASE-HARDENING FIX: this file previously targeted
Binance's SANDBOX/TESTNET endpoint (ex.set_sandbox_mode(True)) and claimed
that matched "QUANTEX's default cfg['testnet']=True". Verified directly
against the current source (quantex_engine.py's CONFIG dict): the actual
defaults are exchange="kraken" (via QUANTEX_EXCHANGE env var, default
"kraken"), market_data_mode="public", testnet=False -- i.e. real Kraken
PUBLIC market data, not any exchange's sandbox/testnet. This checker now
tests exactly that path instead, so a pass/fail here actually predicts
whether the documented paper workflow (python app.py, public Kraken data,
dry_run=True) can reach real market data -- not an unrelated exchange's
unrelated sandbox.

Timeframes below are hand-matched to quantex_engine.TIMEFRAME_SECONDS in
the current release candidate (verified equal, this session):
{'1m': 60, '5m': 300, '15m': 900, '30m': 1800, '1h': 3600, '4h': 14400, '1d': 86400}
"""
import ccxt
import sys
from datetime import datetime, timezone, timedelta

EXCHANGE = "kraken"
MODE = "public"       # matches QUANTEX's actual default: market_data_mode="public",
                       # testnet=False (real exchange, public unauthenticated
                       # endpoints only -- no sandbox, no credentials, no orders)
SYMBOL = "BTC/USDT"
TIMEFRAMES = ["1m", "5m", "15m", "30m", "1h", "4h", "1d"]   # QUANTEX's 7 supported, exactly
TIMEFRAME_SECONDS = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800,
                      "1h": 3600, "4h": 14400, "1d": 86400}


def classify(exc):
    # Same 5-way priority QUANTEX itself uses (Phase 8).
    if isinstance(exc, ccxt.AuthenticationError):
        return "auth"
    if isinstance(exc, ccxt.BadSymbol):
        return "config"
    if isinstance(exc, ccxt.NetworkError):
        return "network"
    if isinstance(exc, ccxt.ExchangeError):
        return "exchange_error"
    return "unknown"


def main() -> int:
    print("QUANTEX read-only connectivity check -- no orders will be placed.")
    print(f"EXCHANGE: {EXCHANGE}")
    print(f"MODE: {MODE}")
    print(f"SYMBOL: {SYMBOL}\n")

    results = []   # per-timeframe: "ok" | "fail"

    ex = ccxt.kraken({"enableRateLimit": True})

    print("[init] exchange constructed OK (public mode -- no API key, no sandbox)\n")

    print("[server time]")
    try:
        server_ms = ex.fetch_time()
        print(f"    OK: {datetime.fromtimestamp(server_ms/1000, tz=timezone.utc).isoformat()}\n")
    except Exception as exc:
        print(f"    FAILED [{classify(exc)}]: {exc}")
        print("\nCONNECTIVITY RESULT: FAIL")
        print("(cannot reach the exchange at all -- check internet/DNS before going further)")
        return 1

    print("[market loading]")
    try:
        markets = ex.load_markets()
        print(f"    OK: {len(markets)} markets loaded, {SYMBOL} available: {SYMBOL in markets}\n")
        if SYMBOL not in markets:
            print(f"CONNECTIVITY RESULT: FAIL ({SYMBOL} missing from loaded markets)")
            return 1
    except Exception as exc:
        print(f"    FAILED [{classify(exc)}]: {exc}")
        print("\nCONNECTIVITY RESULT: FAIL")
        return 1

    for tf in TIMEFRAMES:
        print(f"TIMEFRAME: {tf}")
        try:
            ohlcv = ex.fetch_ohlcv(SYMBOL, timeframe=tf, limit=5)
            if not ohlcv:
                print("  CANDLE COUNT: 0")
                print("  VERDICT: FAILED -- empty candle list returned\n")
                results.append("fail")
                continue
            last_open = datetime.fromtimestamp(ohlcv[-1][0] / 1000, tz=timezone.utc)
            interval = TIMEFRAME_SECONDS[tf]
            expected_close = last_open + timedelta(seconds=interval)
            now = datetime.now(timezone.utc)
            age_since_close = (now - expected_close).total_seconds()

            if age_since_close < 0:
                verdict = "STILL FORMING (normal on a live feed)"
                results.append("ok")
            elif age_since_close < interval:
                verdict = "OK -- most recently closed candle, feed looks live"
                results.append("ok")
            else:
                verdict = f"SUSPECT STALE -- {age_since_close/3600:.1f}h past its own close time"
                results.append("fail")

            print(f"  CANDLE COUNT: {len(ohlcv)}")
            print(f"  LAST OPEN: {last_open.isoformat()}")
            print(f"  EXPECTED CLOSE: {expected_close.isoformat()}")
            print(f"  CURRENT AGE SINCE CLOSE: {age_since_close:.1f}s")
            print(f"  VERDICT: {verdict}\n")
        except Exception as exc:
            print(f"  VERDICT: FAILED [{classify(exc)}]: {exc}\n")
            results.append("fail")

    if all(r == "ok" for r in results):
        overall = "PASS"
        exit_code = 0
    elif all(r == "fail" for r in results):
        overall = "FAIL"
        exit_code = 1
    else:
        overall = "PARTIAL"
        exit_code = 1

    print(f"CONNECTIVITY RESULT: {overall}")
    print("No orders were placed at any point in this script.")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
