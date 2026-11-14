# TROUBLESHOOTING.md

## "Most symbols show OFFLINE, only one connects"
Fixed in RS-1 (see `RUNTIME_STABILIZATION_REPORT.md` Task 1) — was an
uncaught `SystemExit` killing the entire startup sequence partway
through the watchlist. If you still see this after updating to this
package, check the logs for `SymbolWorker[...]: startup failed,
entering cooldown` — that's the new, correct behavior (a real failure,
now isolated to one symbol instead of killing everything after it).

## "Validate fail attempt N: stale (X.Xh)" in the logs
Timezone and validation-logic bugs were both ruled out by direct
testing (see `RUNTIME_STABILIZATION_REPORT.md` Task 4). The leading
hypothesis is testnet market sparsity. **Check the same log line for
`mode=`** — RS-1 added this field specifically to answer this question:
- `mode=TESTNET` → consistent with the leading hypothesis; consider
  testing with `testnet=False` if you want to rule it in/out further.
- `mode=LIVE` → the testnet hypothesis is wrong; this needs further
  investigation with real log data, which this diagnostic now provides
  the basis for.

## Dashboard shows a confusing or contradictory status
Should no longer happen after RS-1 Task 5 — `/api/status` now serves a
reconciled value; if the background thread has died, you'll see
`scanner_status: "crashed"` explicitly rather than a frozen,
contradictory combination. If you see something that still looks wrong,
that's a new finding worth reporting with the exact JSON from
`/api/status`.

## A symbol shows `error_cooldown` and never seems to come back
Check `retry_count`/`max_retries`/`next_retry_at` in that symbol's
`/api/status` entry. If `retry_count` has reached `max_retries`, it's
now `error_permanent` (a distinct state) — the scanner has stopped
retrying that symbol for this session. Restart the scanner (Stop, then
Start) to give it a fresh attempt.

## `python setup_check.py` reports `flask_socketio` missing
Run `install_requirements.bat` (or `pip install -r requirements.txt`) first — this
package's `requirements.txt` includes `flask-socketio`. This is a real,
mandatory dependency for the dashboard, not optional.

## `psutil` warning in setup_check.py
New, optional dependency added in RS-1 for `/api/runtime-health`'s
memory/CPU fields. The scanner runs fine without it — those two fields
simply report as unavailable.
