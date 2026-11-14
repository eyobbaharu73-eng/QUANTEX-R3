# NEXT_TASKS.md

## Immediate — before or during first real paper trading
1. **Get `templates/index.html` into this project's history.** Everything
   else has now been tested; this file is the one piece nobody has
   verified, because nobody has provided it.
2. **Run on a machine with real exchange access.** Watch
   `/api/runtime-health` and the logs for `mode=TESTNET` on any "stale
   candle" warnings — this is the one open question from the prior
   debugging session that RS-1 made answerable but couldn't answer
   from a sandboxed environment.
3. **Confirm `worker_max_retries`/`worker_cooldown_base_sec`/
   `worker_cooldown_max_sec` defaults (5, 60s, 3600s) are sensible for
   your actual exchange's rate-limit behavior** — these are new,
   configurable-but-defaulted values; RS-1 picked reasonable defaults,
   not values tuned against your specific exchange.

## Not started, and why (unchanged from every prior session's guidance)
- **Stage F2 (dynamic timeframe switching)** — the multiple-comparisons
  argument from the original debugging session is unaffected by
  anything in RS-1.
- **`DataFetcher._init_ex()`'s broad exception handling** — a real,
  disclosed limitation (see `KNOWN_BUGS.md`'s RS-1 addendum), not fixed
  this pass because it wasn't part of RS-1's defined scope.

## Only after the above
Begin real paper-trade collection. Every prior session's own
documentation has said the same thing from the start: the bottleneck is
real trade evidence, not more code or process.
