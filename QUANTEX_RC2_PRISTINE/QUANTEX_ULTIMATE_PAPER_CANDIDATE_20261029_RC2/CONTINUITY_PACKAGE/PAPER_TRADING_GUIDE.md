# PAPER_TRADING_GUIDE.md
### Consolidates INSTALL.md / README_STAGE_F1.md (both in docs/) with what RS-1 added. For full original detail, read those two directly — this is the updated quick path.

## 1. Install
```
install_requirements.bat     (Windows)  or  pip install -r requirements.txt --break-system-packages
python setup_check.py
```
Confirm this reports mandatory dependencies OK. `psutil` is new and
optional (RS-1) — a warning about it is fine, not a blocker.

## 2. Start
```
run_dashboard.bat     (Windows)  or  python app.py
```
Open `http://localhost:5000` (or `$QUANTEX_PORT` if set).

## 3. Configure, on the Control tab
Watchlist, timeframe, initial equity, max concurrent positions/risk —
unchanged from the original Stage F1 design. **New in RS-1, optional**:
`worker_max_retries` (default 5), `worker_cooldown_base_sec` (default
60), `worker_cooldown_max_sec` (default 3600) — control how a symbol
that fails to start or evaluate gets retried before being marked
permanently failed for the session. Defaults are reasonable but not
tuned against any specific exchange's real rate-limit behavior.

## 4. Start the scanner, watch it properly this time
- **Overview tab**: heatmap now shows two new tile colors —
  `error_cooldown` (amber, will retry automatically) and
  `error_permanent` (red, distinctly flagged, won't retry this session).
- **New: `GET /api/runtime-health`** — worker counts by state, uptime,
  last successful candle/signal, and (if `psutil` installed) memory/CPU.
  Check this periodically during a long run, not just the dashboard.
- **Logs** (`logs/system.log`, `logs/errors.log`) now carry structured
  detail per RS-1 Tasks 3-4 — symbol, exception type, retry count,
  thread id, and (for every candle fetch) exchange/mode/candle-age.

## 5. If something looks wrong
See `TROUBLESHOOTING.md` first — it's built directly from the bugs
found and fixed this session, not generic advice.

## 6. What "stop" actually means now
Unchanged from the original design: if a worker is mid-retry against an
unreachable exchange, `/api/stop` honestly reports "stopping" (not a
premature "stopped") until that retry loop actually returns. RS-1 didn't
change this behavior, only made the surrounding state correctly
reconcile once it does finish.
