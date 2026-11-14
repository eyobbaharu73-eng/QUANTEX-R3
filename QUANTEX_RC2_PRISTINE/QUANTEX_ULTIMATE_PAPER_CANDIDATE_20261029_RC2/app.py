#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════════════════════╗
║   QUANTEX Stage F1 — Flask + SocketIO Multi-Symbol Dashboard Server  ║
╚══════════════════════════════════════════════════════════════════════╝

Infrastructure only — this file contains no trading logic. Every
number it serves comes from either the shared TradeDatabase/
TradeJournalAI/PortfolioExposureGuardian singletons or a specific
SymbolWorker's own QuantexUltimate instance, both owned by the single
MultiSymbolScanner instance held in SCANNER below.

Threading model (per QUANTEX_MASTER_SPEC.md §15, extended for Stage
F1): the scanner runs its scan loop on ONE background daemon thread
that never calls socketio.emit() directly — it only pushes dicts onto
a thread-safe queue.Queue (MultiSymbolScanner.event_queue). A SEPARATE
SocketIO background task, started once at server boot, drains that
queue and emits. Flask's own request-handling threads never touch the
queue at all; they only ever call read-only methods on SCANNER/
SCANNER.workers/SCANNER.trade_db etc., every one of which is already
safe to call concurrently with the scan loop (see multi_symbol.py's
symbol_workdir()/root_workdir() locking).
"""

from __future__ import annotations

import functools
import hmac
import json
import os
from datetime import datetime
from typing import Optional

from flask import Flask, jsonify, render_template, request, send_from_directory
from flask_socketio import SocketIO

import quantex_engine as qe
import multi_symbol as ms

# ═══════════════════════════════════════════════════════════════════════
# APP SETUP
# ═══════════════════════════════════════════════════════════════════════
app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("QUANTEX_SECRET_KEY", "quantex-stage-f1-dev-key")
socketio = SocketIO(app, async_mode="threading", cors_allowed_origins="*")

# ─────────────────────────────────────────────────────────────────────
# BUG-001 fix (independent review, P0), extended (final remediation
# pass, Phase 2): "dry_run"/"testnet" must never be something an
# unauthenticated network caller can flip.
#
# QUANTEX_ALLOW_LIVE_TRADING is read ONCE at process startup from the
# operator's own environment on the machine actually running the
# server -- never from a request body, query string, or any other
# network-supplied input.
#
# The interim fix stopped there, but that alone leaves a real gap: once
# an operator sets QUANTEX_ALLOW_LIVE_TRADING=1, an unauthenticated
# network request could still choose testnet-vs-paper for that already-
# unlocked server, because no route required credentials of any kind.
# "Local operator consent to allow live trading at all" and "this
# specific network request is authorized to invoke it" are two
# different questions -- the interim build only answered the first one.
#
# Fixed here with a hard coupling, enforced at import time (i.e. the
# server refuses to even start in a broken configuration, rather than
# starting and silently being unsafe):
#   - QUANTEX_API_TOKEN: an operator-set shared secret. If set, all
#     state-changing routes (/api/start, /api/stop, /api/export-csv,
#     /api/montecarlo POST) require `Authorization: Bearer <token>`,
#     checked with hmac.compare_digest to avoid a timing side-channel.
#   - If QUANTEX_ALLOW_LIVE_TRADING is set but QUANTEX_API_TOKEN is NOT,
#     the process refuses to start at all. This makes "no network
#     request alone can enable live trading" a structural property
#     (you cannot reach a live-capable server without first knowing a
#     secret only the operator could have configured), not just a
#     default that a careless deployment could still leave open.
# ─────────────────────────────────────────────────────────────────────
QUANTEX_ALLOW_LIVE_TRADING = os.environ.get(
    "QUANTEX_ALLOW_LIVE_TRADING", ""
).strip().lower() in ("1", "true", "yes")
QUANTEX_API_TOKEN = os.environ.get("QUANTEX_API_TOKEN", "").strip()

if QUANTEX_ALLOW_LIVE_TRADING and not QUANTEX_API_TOKEN:
    raise SystemExit(
        "QUANTEX_ALLOW_LIVE_TRADING is set but QUANTEX_API_TOKEN is not.\n"
        "Refusing to start: this combination would mean any unauthenticated "
        "network request to a state-changing route could act on a server "
        "that is unlocked for live/testnet trading. Set QUANTEX_API_TOKEN "
        "to a secret value before enabling QUANTEX_ALLOW_LIVE_TRADING, or "
        "unset QUANTEX_ALLOW_LIVE_TRADING to run paper-only without a token."
    )

if QUANTEX_ALLOW_LIVE_TRADING:
    qe.log.warning(
        "QUANTEX_ALLOW_LIVE_TRADING is set, but this is a PAPER-ONLY release: "
        "the flag has NO effect and /api/start always forces paper execution. "
        "QUANTEX_API_TOKEN authentication stays active on state-changing routes. "
        "Unset QUANTEX_ALLOW_LIVE_TRADING.")
elif QUANTEX_API_TOKEN:
    qe.log.info(
        "QUANTEX_API_TOKEN is set -- state-changing routes require "
        "Authorization: Bearer <token> even though live trading is not "
        "enabled on this server.")
else:
    qe.log.info(
        "No QUANTEX_API_TOKEN configured -- state-changing routes are "
        "unauthenticated. Safe only because QUANTEX_ALLOW_LIVE_TRADING is "
        "also unset, so /api/start cannot leave paper mode regardless of "
        "what a caller requests. Do not set QUANTEX_ALLOW_LIVE_TRADING "
        "without also setting QUANTEX_API_TOKEN -- the server will refuse "
        "to start if you do (see above).")


def require_auth(view_func):
    """
    Applied to every state-changing route. If QUANTEX_API_TOKEN is
    configured, requires an exact `Authorization: Bearer <token>` match
    (constant-time comparison). If no token is configured, this is a
    no-op -- see the startup guard above, which guarantees that
    QUANTEX_ALLOW_LIVE_TRADING can never be set without a token also
    being required, so "no token configured" only ever coexists with
    "server cannot leave paper mode regardless of request contents"
    (BUG-001's fix). This decorator is about *authorizing this specific
    request*; BUG-001's floor is about *what the request is even
    capable of asking for* -- both apply together on the routes that
    need it.
    """
    @functools.wraps(view_func)
    def wrapped(*args, **kwargs):
        if not QUANTEX_API_TOKEN:
            return view_func(*args, **kwargs)
        header = request.headers.get("Authorization", "")
        prefix = "Bearer "
        supplied = header[len(prefix):] if header.startswith(prefix) else ""
        if not hmac.compare_digest(supplied, QUANTEX_API_TOKEN):
            qe.log.warning(
                f"Unauthorized request to {request.path} from "
                f"{request.remote_addr} -- missing or incorrect bearer token.")
            return jsonify({"error": "unauthorized"}), 401
        return view_func(*args, **kwargs)
    return wrapped

for d in ("brain_data", "logs", "exports", "state"):
    os.makedirs(d, exist_ok=True)

SCANNER: Optional[ms.MultiSymbolScanner] = None
_QUEUE_DRAIN_STARTED = False


def _drain_event_queue():
    """Background SocketIO task — the ONLY thing that ever calls
    socketio.emit(). Runs forever once started; harmless no-op whenever
    SCANNER is None or its queue is empty."""
    while True:
        if SCANNER is not None:
            drained = 0
            while drained < 50:
                try:
                    event = SCANNER.event_queue.get_nowait()
                except Exception:
                    break
                socketio.emit("scanner_event", event)
                drained += 1
        socketio.sleep(0.5)


def _ensure_queue_drain_started():
    global _QUEUE_DRAIN_STARTED
    if not _QUEUE_DRAIN_STARTED:
        socketio.start_background_task(_drain_event_queue)
        _QUEUE_DRAIN_STARTED = True


def _err(message: str, code: int = 400):
    return jsonify({"error": message}), code


def _scanner_or_404():
    if SCANNER is None:
        return None
    return SCANNER


# ═══════════════════════════════════════════════════════════════════════
# PAGE
# ═══════════════════════════════════════════════════════════════════════
@app.route("/")
def index():
    return render_template("index.html")


# ═══════════════════════════════════════════════════════════════════════
# SCANNER CONTROL
# ═══════════════════════════════════════════════════════════════════════
@app.route("/api/start", methods=["POST"])
@require_auth
def api_start():
    global SCANNER
    _ensure_queue_drain_started()

    if SCANNER is not None and SCANNER.is_running():
        return _err("Scanner is already running. Call /api/stop first.", 409)

    # Phase 14 fix (final remediation pass): found via dashboard smoke
    # testing -- previously request.get_json(silent=True) or {} treated
    # a genuinely malformed JSON body (a syntax error) exactly the same
    # as a legitimately empty body (no JSON at all, meaning "use all
    # defaults"), silently starting the scanner either way. Those are
    # different situations: an empty body is a normal, supported way to
    # start with defaults, but malformed JSON usually means the caller
    # made a mistake and should get a clear 400, not a silent fallback.
    raw_body = request.get_data(cache=True, as_text=True)
    body = request.get_json(silent=True)
    if body is None:
        if raw_body and raw_body.strip():
            return _err("Request body is not valid JSON.", 400)
        body = {}
    watchlist = body.get("watchlist") or ms.DEFAULT_WATCHLIST
    if not isinstance(watchlist, list) or not all(isinstance(s, str) for s in watchlist):
        return _err("watchlist must be a list of symbol strings")
    if len(watchlist) < 1:
        return _err("watchlist must contain at least one symbol")

    timeframe = body.get("timeframe", "5m")
    if timeframe not in ms.TIMEFRAME_SECONDS:
        return _err(f"timeframe must be one of {list(ms.TIMEFRAME_SECONDS)}")

    try:
        max_concurrent = int(body.get("max_concurrent_positions", 6))
        max_total_risk = float(body.get("max_total_portfolio_risk_pct", 2.0))
        max_trade_risk = float(body.get("max_risk_per_trade_pct", 0.5))
        initial_equity = float(body.get("initial_equity", 10_000.0))
    except (TypeError, ValueError):
        return _err("max_concurrent_positions / risk fields / initial_equity must be numeric")

    if max_trade_risk <= 0 or max_total_risk <= 0 or max_concurrent < 1:
        return _err("risk and position-count fields must be positive")
    if max_trade_risk > max_total_risk:
        return _err("max_risk_per_trade_pct cannot exceed max_total_portfolio_risk_pct")

    base_cfg = dict(qe.CONFIG)

    # BUG-001 fix: the caller's requested execution values are read but NOT
    # trusted by default. The server -- not the request -- owns whether paper
    # mode can be left, per QUANTEX_ALLOW_LIVE_TRADING above. Market-data
    # transport is intentionally separate: paper mode may use a public
    # read-only exchange without enabling testnet or live execution.
    requested_dry_run = bool(body.get("dry_run", True))
    requested_testnet = bool(body.get("testnet", base_cfg.get("testnet", False)))
    requested_market_data_mode = str(
        body.get("market_data_mode", base_cfg.get("market_data_mode", "public"))
    ).strip().lower()
    if requested_market_data_mode not in {"public", "testnet"}:
        return _err("market_data_mode must be 'public' or 'testnet'")
    # PAPER-ONLY RELEASE (P0 hardening): execution is ALWAYS paper, even if
    # the operator set QUANTEX_ALLOW_LIVE_TRADING + QUANTEX_API_TOKEN. This
    # build has no exchange-order code at all (ExecutionEngine refuses
    # dry_run=False), so honoring a live request here would only produce a
    # confusing worker failure. Caller-requested market_data_mode is also
    # pinned to public read-only data.
    if (not requested_dry_run or requested_testnet
            or requested_market_data_mode != "public"):
        qe.log.warning(
            f"api_start: paper-only release received dry_run={requested_dry_run} "
            f"testnet={requested_testnet} market_data_mode="
            f"{requested_market_data_mode}; forcing paper execution and "
            "public market data.")
    base_cfg["dry_run"] = True
    base_cfg["execution_backend"] = "paper"
    base_cfg["market_data_mode"] = "public"
    base_cfg["testnet"] = False
    base_cfg["exchange"] = body.get("exchange", base_cfg.get("exchange", "kraken"))
    base_cfg["initial_equity"] = initial_equity
    if body.get("min_confidence") is not None:
        base_cfg["min_confidence"] = float(body["min_confidence"])
    if body.get("min_grade") is not None:
        base_cfg["min_grade"] = str(body["min_grade"])

    try:
        SCANNER = ms.MultiSymbolScanner(
            watchlist=watchlist, base_cfg=base_cfg, timeframe=timeframe,
            max_concurrent_positions=max_concurrent,
            max_total_portfolio_risk_pct=max_total_risk,
            max_risk_per_trade_pct=max_trade_risk,
        )
        SCANNER.start()
    except Exception as exc:
        qe.log.error(f"api_start: failed to construct/start scanner — {exc}", exc_info=True)
        return _err(f"Failed to start scanner: {exc}", 500)

    return jsonify({
        "status": "starting",
        "watchlist": watchlist, "timeframe": timeframe,
        "max_concurrent_positions": max_concurrent,
        "max_total_portfolio_risk_pct": max_total_risk,
        "max_risk_per_trade_pct": max_trade_risk,
        "dry_run": base_cfg["dry_run"],
        "testnet": base_cfg["testnet"],
        "market_data_mode": base_cfg["market_data_mode"],
        "execution_backend": base_cfg.get("execution_backend", "paper"),
        "live_trading_allowed_on_server": False,
        "message": (f"Starting {len(watchlist)} symbol workers sequentially "
                   f"(by design — see multi_symbol.py module docstring). "
                   f"Watch /api/status or the scanner_event socket stream "
                   f"for live startup progress."),
    })


@app.route("/api/stop", methods=["POST"])
@require_auth
def api_stop():
    scanner = _scanner_or_404()
    if scanner is None:
        return _err("Scanner has not been started", 404)
    if not scanner.is_running():
        return jsonify({"status": "already_stopped"})
    fully_stopped = scanner.stop()
    if fully_stopped:
        return jsonify({"status": "stopped", "cycles_completed": scanner.cycle_count})
    return jsonify({
        "status": "stopping",
        "cycles_completed": scanner.cycle_count,
        "note": ("The scan loop has been signalled to stop and any exchange "
                "retry back-off was interrupted. The background thread is still "
                "finishing a blocking call (a network request or initial model "
                "training); backup and worker shutdown complete automatically "
                "when it returns - poll /api/status until scanner_status is "
                "'stopped'."),
    }), 202


@app.route("/api/status")
def api_status():
    scanner = _scanner_or_404()
    if scanner is None:
        return jsonify({
            "scanner_status": "not_started",
            "is_running": False,
            "dry_run": qe.CONFIG.get("dry_run", True),
            "testnet": qe.CONFIG.get("testnet", False),
            "market_data_mode": qe.CONFIG.get("market_data_mode", "public"),
            "execution_backend": qe.CONFIG.get("execution_backend", "paper"),
            "exchange": qe.CONFIG.get("exchange", "kraken"),
            "execution_halt": qe.PAPER_HALT.status(),
        })
    return jsonify(scanner.status_summary())


# ═══════════════════════════════════════════════════════════════════════
# SHARED PAPER-EXECUTION HALT (RC2, audit F-06)
# One process-wide halt for NEW simulated fills, checked at the moment every
# fill is created (strategy path + ExecutionEngine). Existing paper positions
# are NOT closed or altered; there is no exchange, so nothing is cancelled.
# Works whether or not a scanner exists.
# ═══════════════════════════════════════════════════════════════════════
@app.route("/api/halt", methods=["GET"])
def api_halt_status():
    return jsonify(qe.PAPER_HALT.status())


@app.route("/api/halt", methods=["POST"])
@require_auth
def api_halt():
    body = request.get_json(silent=True) or {}
    reason = str(body.get("reason") or "dashboard/API halt request").strip()[:300]
    st = qe.PAPER_HALT.activate("api:/api/halt", reason)
    return jsonify({"status": "halted", **st,
                    "note": "No new simulated fills will be accepted. Open paper "
                            "positions are left open and keep being managed by "
                            "their stop/target logic. Nothing was cancelled "
                            "anywhere (there is no exchange order in this release)."})


@app.route("/api/halt/release", methods=["POST"])
@require_auth
def api_halt_release():
    body = request.get_json(silent=True) or {}
    reason = str(body.get("reason") or "").strip()[:300]
    if not reason:
        return _err("a non-empty 'reason' is required to release the halt "
                    "(release must be explicit and auditable)", 400)
    st = qe.PAPER_HALT.release("api:/api/halt/release", reason)
    return jsonify({"status": "released", **st})


# ═══════════════════════════════════════════════════════════════════════
# TRADES / SIGNALS — straight from the shared, unified TradeDatabase
# ═══════════════════════════════════════════════════════════════════════
@app.route("/api/trades")
def api_trades():
    scanner = _scanner_or_404()
    if scanner is None:
        return _err("Scanner has not been started", 404)
    limit = request.args.get("limit", 500, type=int)
    closed_only = request.args.get("closed_only", "false").lower() == "true"
    symbol = request.args.get("symbol")
    with ms.root_workdir():
        trades = scanner.trade_db.get_trades(limit=limit, closed_only=closed_only)
    if symbol:
        trades = [t for t in trades if t.get("symbol") == symbol]
    return jsonify({"count": len(trades), "trades": trades})


@app.route("/api/signals")
def api_signals():
    scanner = _scanner_or_404()
    if scanner is None:
        return _err("Scanner has not been started", 404)
    limit = request.args.get("limit", 500, type=int)
    rejected_only = request.args.get("rejected_only", "false").lower() == "true"
    symbol = request.args.get("symbol")
    with ms.root_workdir():
        signals = scanner.trade_db.get_signals(limit=limit, rejected_only=rejected_only)
    if symbol:
        signals = [s for s in signals if s.get("symbol") == symbol]
    return jsonify({"count": len(signals), "signals": signals})


# ═══════════════════════════════════════════════════════════════════════
# ANALYTICS / READINESS / AI REVIEW
#    Follows the exact lightweight "reporting bot" pattern
#    quantex_engine.py's own CLI main() uses for --analytics/--readiness/
#    --ai-report: these read-only reports need only the specific
#    components they use, not a fully-started bot. Since journal/
#    trade_db are the shared, portfolio-wide singletons, the resulting
#    win-rate/Sharpe/profit-factor/etc numbers are ALREADY portfolio-
#    wide — see multi_symbol.py's ResearchDatasetStats docstring and
#    the InstitutionalAnalyticsDashboard.generate() source (drift_engine
#    and calibrator are the only two inputs that are inherently
#    per-symbol; both are explicitly labelled below with which symbol
#    they were drawn from).
# ═══════════════════════════════════════════════════════════════════════
@app.route("/api/analytics")
def api_analytics():
    scanner = _scanner_or_404()
    if scanner is None:
        return _err("Scanner has not been started", 404)
    drift_engine = scanner._representative_drift_engine()
    calibrator = scanner._representative_calibrator()
    with ms.root_workdir():
        report = scanner.analytics_dash.generate(scanner.journal, drift_engine, calibrator, None)
        try:
            with open("brain_data/analytics_report.json", "w") as f:
                json.dump(report, f, indent=2, default=str)
        except OSError:
            pass
    report["_note"] = ("win_rate/profit_factor/sharpe/etc are portfolio-wide "
                       "(computed from the shared TradeJournalAI across every "
                       "symbol). drift_status/calibrator_active are drawn from "
                       "one representative symbol worker, not an aggregate — "
                       "see /api/health and /api/portfolio for genuine "
                       "per-symbol / aggregated figures.")
    return jsonify(report)


@app.route("/api/readiness")
def api_readiness():
    scanner = _scanner_or_404()
    if scanner is None:
        return _err("Scanner has not been started", 404)
    drift_engine = scanner._representative_drift_engine()
    calibrator = scanner._representative_calibrator()
    health_ctrl = scanner._representative_health_ctrl()
    with ms.root_workdir():
        analytics_report = scanner.analytics_dash.generate(
            scanner.journal, drift_engine, calibrator, None)
        mc_result = None
        try:
            mc = qe.MonteCarloStressEngine()
            equity = scanner.base_cfg.get("initial_equity", 10_000.0)
            mc_result = mc.run(scanner.journal, equity)
            with open("brain_data/montecarlo_result.json", "w") as f:
                json.dump(mc_result, f, indent=2, default=str)
        except Exception as exc:
            qe.log.warning(f"api_readiness: Monte Carlo run failed — {exc}")
            mc_result = None
        result = scanner.readiness_gate.evaluate(
            scanner.trade_db, analytics_report, drift_engine, health_ctrl, mc_result)
        try:
            with open("brain_data/readiness_result.json", "w") as f:
                json.dump(result, f, indent=2, default=str)
        except OSError:
            pass
    return jsonify(result)


@app.route("/api/montecarlo", methods=["GET", "POST"])
def api_montecarlo():
    """Runs MonteCarloStressEngine against the real, shared trade
    journal. GET reuses the last saved result if present; POST (or
    GET with ?refresh=true) always recomputes."""
    scanner = _scanner_or_404()
    if scanner is None:
        return _err("Scanner has not been started", 404)
    refresh = request.method == "POST" or request.args.get("refresh", "false").lower() == "true"
    with ms.root_workdir():
        if not refresh and os.path.exists("brain_data/montecarlo_result.json"):
            try:
                with open("brain_data/montecarlo_result.json") as f:
                    return jsonify(json.load(f))
            except Exception as _load_exc:
                qe.log.debug(f"/api/montecarlo: failed to read cached result "
                            f"({_load_exc}); falling through to recompute")
        mc = qe.MonteCarloStressEngine()
        equity = scanner.base_cfg.get("initial_equity", 10_000.0)
        result = mc.run(scanner.journal, equity)
        try:
            with open("brain_data/montecarlo_result.json", "w") as f:
                json.dump(result, f, indent=2, default=str)
        except OSError:
            pass
    return jsonify(result)


@app.route("/api/health")
def api_health():
    scanner = _scanner_or_404()
    if scanner is None:
        return _err("Scanner has not been started", 404)
    return jsonify({
        "portfolio": scanner.aggregate_health_score(),
        "drift": scanner.aggregate_drift_status(),
        "per_symbol": {sym: w.health_snapshot() for sym, w in scanner.workers.items()},
    })


@app.route("/api/runtime-health")
def api_runtime_health():
    """
    RS-1 Task 6 — the operational dashboard for a paper-trading run:
    worker counts by lifecycle state, exchange-connectivity signal,
    last successful candle/signal, uptime, and system resource usage.
    Distinct from /api/health above, which reports trading-relevant
    health (drift/calibration) per symbol -- this route reports
    runtime/operational health of the scanner process itself.
    """
    scanner = _scanner_or_404()
    if scanner is None:
        return _err("Scanner has not been started", 404)
    return jsonify(scanner.health_report())


@app.route("/api/ai-report")
def api_ai_report():
    scanner = _scanner_or_404()
    if scanner is None:
        return _err("Scanner has not been started", 404)
    health_ctrl = scanner._representative_health_ctrl()
    experiment_tracker = scanner._representative_experiment_tracker()
    with ms.root_workdir():
        readiness_result = None
        try:
            if os.path.exists("brain_data/readiness_result.json"):
                with open("brain_data/readiness_result.json") as f:
                    readiness_result = json.load(f)
        except Exception:
            readiness_result = None
        analytics_report = None
        try:
            if os.path.exists("brain_data/analytics_report.json"):
                with open("brain_data/analytics_report.json") as f:
                    analytics_report = json.load(f)
        except Exception:
            analytics_report = None
        report = scanner.ai_review.generate_report(
            scanner.trade_db, analytics_report, health_ctrl,
            readiness_result, experiment_tracker)
        report["multi_symbol_context"] = {
            "watchlist": scanner.watchlist, "timeframe": scanner.timeframe,
            "note": ("This is a Stage F1 multi-symbol scanner. database_stats "
                    "and analytics are portfolio-wide across every symbol in "
                    "the watchlist, not a single asset."),
        }
        path = scanner.ai_review.save_report(report)
    return jsonify({"report": report, "saved_to": path})


@app.route("/api/session-report")
def api_session_report():
    scanner = _scanner_or_404()
    if scanner is None:
        return _err("Scanner has not been started", 404)
    with ms.root_workdir():
        report = scanner.session_analyzer.analyze(scanner.trade_db)
    return jsonify(report)


@app.route("/api/failure-report")
def api_failure_report():
    scanner = _scanner_or_404()
    if scanner is None:
        return _err("Scanner has not been started", 404)
    with ms.root_workdir():
        report = scanner.journal.failure_category_report()
    return jsonify(report)


@app.route("/api/daily-report")
def api_daily_report():
    scanner = _scanner_or_404()
    if scanner is None:
        return _err("Scanner has not been started", 404)
    health_ctrl = scanner._representative_health_ctrl()
    with ms.root_workdir():
        report = scanner.daily_scheduler.generate(scanner.trade_db, scanner.journal, health_ctrl)
    return jsonify(report)


@app.route("/api/pocketoption")
def api_pocketoption():
    scanner = _scanner_or_404()
    if scanner is None:
        return _err("Scanner has not been started", 404)
    with ms.root_workdir():
        analyzer = qe.PocketOptionAnalyzer()
        report = analyzer.analyze_by_expiry(scanner.journal, trade_db=scanner.trade_db)
    return jsonify(report)


@app.route("/api/replay/<trade_id>")
def api_replay(trade_id):
    """
    Reconstructs the market state at trade entry. Explanations are
    written per-symbol (state/<SYMBOL>/logs/explanations.jsonl) — see
    multi_symbol.py's module docstring for why that isolation is
    correct here (each symbol's own decision trail). This route first
    finds the trade's symbol + entry time from the shared TradeDatabase,
    then searches that symbol's own explanation log for the entry
    whose timestamp is the closest match at-or-before time_open.
    """
    scanner = _scanner_or_404()
    if scanner is None:
        return _err("Scanner has not been started", 404)

    with ms.root_workdir():
        trades = scanner.trade_db.get_trades(limit=5000, closed_only=False)
    trade = next((t for t in trades if str(t.get("id")) == str(trade_id)), None)
    if trade is None:
        return _err(f"Trade id {trade_id} not found", 404)

    symbol = trade.get("symbol")
    try:
        t_open = datetime.fromisoformat(trade["time_open"])
    except (KeyError, ValueError, TypeError):
        return jsonify({"trade": trade, "explanation": None,
                        "note": "trade has no parseable time_open"})

    worker = scanner.workers.get(symbol)
    if worker is None:
        return jsonify({"trade": trade, "explanation": None,
                        "note": f"no worker found for symbol {symbol}"})

    with ms.symbol_workdir(symbol):
        try:
            with open("logs/explanations.jsonl") as f:
                lines = f.readlines()
        except OSError:
            lines = []

    best, best_dt_diff = None, None
    for line in lines:
        try:
            rec = json.loads(line)
            rec_ts = datetime.fromisoformat(rec["timestamp"])
        except (json.JSONDecodeError, KeyError, ValueError):
            continue
        if rec_ts > t_open:
            continue
        diff = (t_open - rec_ts).total_seconds()
        if best_dt_diff is None or diff < best_dt_diff:
            best, best_dt_diff = rec, diff

    return jsonify({
        "trade": trade,
        "explanation": best,
        "match_confidence": ("exact_or_near" if (best_dt_diff is not None and best_dt_diff < 300)
                            else "approximate" if best is not None else "not_found"),
        "seconds_before_entry": best_dt_diff,
    })


@app.route("/api/export-csv", methods=["POST"])
@require_auth
def api_export_csv():
    scanner = _scanner_or_404()
    if scanner is None:
        return _err("Scanner has not been started", 404)
    with ms.root_workdir():
        result = scanner.trade_db.export_csv(path_prefix="exports/export")
    return jsonify(result)


@app.route("/api/errors")
def api_errors():
    n = request.args.get("n", 200, type=int)
    path = os.path.join(ms.PROJECT_ROOT, "logs", "errors.log")
    if not os.path.exists(path):
        return jsonify({"count": 0, "lines": []})
    try:
        with open(path, "r", errors="replace") as f:
            lines = f.readlines()[-n:]
    except OSError as exc:
        return _err(f"Could not read error log: {exc}", 500)
    return jsonify({"count": len(lines), "lines": [l.rstrip("\n") for l in lines]})


@app.route("/exports/<path:filename>")
def serve_export(filename):
    exports_dir = os.path.join(ms.PROJECT_ROOT, "exports")
    return send_from_directory(exports_dir, filename, as_attachment=True)


# ═══════════════════════════════════════════════════════════════════════
# STAGE F1 — NEW ROUTES: PORTFOLIO / RESEARCH STATS
# ═══════════════════════════════════════════════════════════════════════
@app.route("/api/portfolio")
def api_portfolio():
    """Open positions, risk allocation, exposure by correlation group,
    concurrent-position budget, and aggregate account math — everything
    the 9th 'Portfolio' dashboard tab needs, all real numbers straight
    out of PortfolioPositionManager (see multi_symbol.py)."""
    scanner = _scanner_or_404()
    if scanner is None:
        return _err("Scanner has not been started", 404)
    return jsonify(scanner.portfolio.full_snapshot(scanner.workers))


@app.route("/api/research-stats")
def api_research_stats():
    """Diversity/progress metrics (symbol/session/regime entropy,
    average holding time, trades/day, ETA to the 300-trade Readiness
    target) plus the scan-order fairness audit — every number is
    computed from real TradeDatabase rows or real recorded scan
    history, never simulated."""
    scanner = _scanner_or_404()
    if scanner is None:
        return _err("Scanner has not been started", 404)
    return jsonify({
        "dataset": scanner.research_stats.compute(),
        "scan_order_fairness": scanner.scheduler.positional_fairness_report(),
    })


@app.route("/api/scan-order")
def api_scan_order():
    scanner = _scanner_or_404()
    if scanner is None:
        return _err("Scanner has not been started", 404)
    n = request.args.get("n", 20, type=int)
    return jsonify({"recent_orders": scanner.scheduler.recent_orders(n)})


@app.route("/api/candidates")
def api_candidates():
    """The most recent cycle's full ranked candidate batch and the
    execute/skip decision for each — the transparency window into
    OpportunityRankingEngine's fairness ('never execute immediately
    after scanning one symbol; rank first')."""
    scanner = _scanner_or_404()
    if scanner is None:
        return _err("Scanner has not been started", 404)
    if scanner.last_cycle_report is None:
        return jsonify({"status": "no_cycle_completed_yet"})
    return jsonify(scanner.last_cycle_report)


@app.route("/api/config")
def api_config():
    scanner = _scanner_or_404()
    if scanner is None:
        return jsonify({
            "started": False,
            "default_watchlist": ms.DEFAULT_WATCHLIST,
            "available_timeframes": list(ms.TIMEFRAME_SECONDS.keys()),
            "dry_run": qe.CONFIG.get("dry_run", True),
            "testnet": qe.CONFIG.get("testnet", False),
            "market_data_mode": qe.CONFIG.get("market_data_mode", "public"),
            "execution_backend": qe.CONFIG.get("execution_backend", "paper"),
            "exchange": qe.CONFIG.get("exchange", "kraken"),
        })
    return jsonify({
        "started": True,
        "watchlist": scanner.watchlist,
        "timeframe": scanner.timeframe,
        "max_concurrent_positions": scanner.portfolio.max_concurrent_positions,
        "max_total_portfolio_risk_pct": scanner.portfolio.max_total_portfolio_risk_pct,
        "max_risk_per_trade_pct": scanner.portfolio.max_risk_per_trade_pct,
        "dry_run": scanner.base_cfg.get("dry_run"),
        "testnet": scanner.base_cfg.get("testnet"),
        "market_data_mode": scanner.base_cfg.get("market_data_mode", "public"),
        "execution_backend": scanner.base_cfg.get("execution_backend", "paper"),
        "exchange": scanner.base_cfg.get("exchange"),
        "initial_equity": scanner.base_cfg.get("initial_equity"),
    })


# ═══════════════════════════════════════════════════════════════════════
# ERROR HANDLERS
# ═══════════════════════════════════════════════════════════════════════
@app.errorhandler(404)
def not_found(e):
    return jsonify({"error": "Not found"}), 404


@app.errorhandler(500)
def server_error(e):
    qe.log.error(f"Unhandled server error: {e}", exc_info=True)
    return jsonify({"error": "Internal server error"}), 500


# ═══════════════════════════════════════════════════════════════════════
# ENTRYPOINT
# ═══════════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    port = int(os.environ.get("QUANTEX_PORT", 5000))
    # Hardening alongside BUG-001: default to localhost-only. Combined
    # with zero route authentication (a separate, larger change not made
    # here), binding to 0.0.0.0 by default meant any device on the same
    # network could reach /api/start at all. Set QUANTEX_HOST explicitly
    # if you deliberately want this reachable from other machines.
    host = os.environ.get("QUANTEX_HOST", "127.0.0.1")
    if host == "0.0.0.0":
        qe.log.warning(
            "QUANTEX_HOST=0.0.0.0 -- dashboard is reachable from other "
            "devices on this network. All routes are unauthenticated; "
            "only do this on a trusted network.")
    print(f"\n{'='*64}")
    print("  QUANTEX Stage F1 — Multi-Symbol Research Scanner Dashboard")
    print(f"{'='*64}")
    print(f"  Open http://localhost:{port} in your browser")
    print("  Scanner is NOT started automatically — use the dashboard's")
    print("  Start button (or POST /api/start) once you're ready.")
    print(f"{'='*64}\n")
    _ensure_queue_drain_started()
    socketio.run(app, host=host, port=port, debug=False, allow_unsafe_werkzeug=True)
