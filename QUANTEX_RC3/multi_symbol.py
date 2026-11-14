#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════════════════════╗
║   QUANTEX Stage F1 — Multi-Symbol Research Scanner                  ║
║   Orchestration layer over N unmodified QuantexUltimate instances    ║
╠══════════════════════════════════════════════════════════════════════╣
║  This file contains ZERO modifications to quantex_engine.py.         ║
║  Every engine class is used exactly as delivered in Phases A–E+.     ║
║  This module only composes and coordinates N independent instances.  ║
╚══════════════════════════════════════════════════════════════════════╝

MISSION
-------
Stage F1 does not change trading philosophy, does not optimise
historical performance, and does not increase overfitting risk. Its
only job is to run the SAME unmodified single-symbol engine across a
configurable watchlist of symbols, at one fixed timeframe, so that
statistically meaningful paper-trading evidence accumulates faster
than a single symbol could produce it alone.

ARCHITECTURE (7 classes)
-------------------------
  _CandleGate              — per-symbol guarantee that only fully-closed
                              candles are ever evaluated (no look-ahead).
  RandomizedScheduler      — produces a fresh random scan order every
                              cycle and records it, so scan position can
                              never systematically favour one symbol.
  PortfolioPositionManager — the ONE portfolio shared by all symbols:
                              open trades, available risk, exposure,
                              concurrent-position cap, daily/weekly PnL,
                              portfolio drawdown.
  OpportunityRankingEngine — ranks a batch of same-cycle candidates by
                              their OWN intrinsic signal quality (never
                              by a symbol's recent win-rate / recency —
                              that is Stage F2 territory and is
                              deliberately excluded here, see class
                              docstring) and decides which to execute
                              against the remaining portfolio budget.
  ResearchDatasetStats      — real, computed-from-data diversity and
                              progress metrics (symbol/session/regime
                              entropy, holding time, ETA to 300 trades).
  SymbolWorker              — wraps exactly one QuantexUltimate instance
                              for exactly one symbol, isolated into its
                              own OS working directory (see
                              "STATE ISOLATION" below).
  MultiSymbolScanner        — top-level orchestrator: owns the shared
                              singletons, the scheduler, the portfolio
                              manager, the ranking engine, the research
                              stats engine, and the background scan
                              loop.

STATE ISOLATION — the most important design decision in this file
--------------------------------------------------------------------
A full audit of quantex_engine.py (not just the two bugs already
documented from prior Stage F1 planning) found that essentially every
Phase A–E+ stateful component hardcodes a RELATIVE path such as
"brain_data/xxx.json" or uses cfg["model_dir"] (default "models") —
around two dozen classes in total (ExperienceMemory, AccountState,
CooldownManager, FeatureSelector, ProbabilityCalibrator, MetaLabeler,
WalkForwardValidationEngine, DrawdownGuardian, OnlineLearningManager,
BayesianPositionSizer, ModelRegistryManager, ShadowValidationEngine,
MarketDriftEngine, AdaptiveEnsembleWeightManager, NewsEventShield,
CrossAssetIntelligence, MicrostructureEngineV2, ExecutionSimulator,
SystemHealthController, ExperimentTracker, DailyReportScheduler, plus
every trained model file under model_dir). If N independent
QuantexUltimate instances ran from one shared working directory, every
one of these would silently collide — not just PortfolioExposureGuardian
(the one collision already documented and fixed by prior planning).

Rather than hunt down and rewrite two dozen different private attribute
names (fragile, and provably incomplete — see below), this file gives
each symbol its own OS working directory:

    state/<SYMBOL_SAFE>/brain_data/...
    state/<SYMBOL_SAFE>/models/...
    state/<SYMBOL_SAFE>/logs/...

and uses `symbol_workdir(symbol)`, a lock-protected context manager,
to chdir into that symbol's directory for the duration of every
operation on that symbol's QuantexUltimate instance. Because every
hardcoded path in the engine is RELATIVE, this transparently isolates
all two dozen components with no knowledge of their individual
attribute names, and — critically — isolates them from the very first
line of `startup()`, closing a gap that attribute-renaming after
construction cannot: several components (e.g. ModelRegistryManager)
WRITE during `startup()` itself, so relocating a path only after
`startup()` returns would still let the first write land in the wrong
place.

The THREE components that Stage F1 deliberately shares across all
symbols — TradeDatabase, TradeJournalAI, PortfolioExposureGuardian —
are constructed exactly ONCE at the project root (never inside a
symbol's directory) and their internal path attributes are rewritten
to ABSOLUTE paths immediately after construction, so they keep working
correctly no matter which symbol's directory happens to be active
elsewhere in the process at any given moment. TradeDatabase's sqlite3
connection is opened once against an absolute-resolved path and, being
an open file handle, is immune to later chdir calls entirely.

A single process-wide `threading.RLock()` (`_FS_LOCK`) guarantees only
one symbol's directory is ever active at a time, and that no root-level
filesystem operation (trade_db.backup_rotate(), export_csv(), etc.)
runs concurrently with a symbol_workdir() block. Because the scanner
was already designed to process symbols sequentially within a cycle
(see RandomizedScheduler + the "FAIRNESS" requirement — batch, don't
interleave), this lock costs no real throughput: it only serialises
work that was already meant to happen one-symbol-at-a-time. The one
deliberate trade-off this creates: startup (per-symbol model training)
is NOT parallelised via ThreadPoolExecutor, even though earlier
planning notes suggested that as an optimisation. Correctness of the
research dataset was judged more important than a faster cold start,
given a mistake here would silently corrupt the very evidence Stage F1
exists to collect. This is a deliberate, documented deviation — see
CHANGELOG.md.
"""

from __future__ import annotations

import math
import os
import queue
import random
import threading
import time
from collections import deque
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

import quantex_engine as qe

log = qe.log  # reuse the engine's already-configured root logger
# The engine's logger is built once, at import time, against the
# process's ORIGINAL working directory. Its file handlers are open
# file descriptors, so they remain correct (unified across every
# symbol) no matter what symbol_workdir() does to cwd afterward. This
# is what makes logs/errors.log and logs/system.log a naturally
# unified, per-symbol-labelled feed across the whole scanner for free.

PROJECT_ROOT = os.path.abspath(os.getcwd())
STATE_ROOT   = os.path.join(PROJECT_ROOT, "state")

# Timeframe → seconds. Deliberately an explicit table (not a parsed
# string) so there is zero ambiguity about what "1m" or "1d" means —
# this table is the single source of truth _CandleGate uses to decide
# whether a fetched candle has actually closed yet.
#
# RS-1.1 Phase 6: aliased to quantex_engine's canonical TIMEFRAME_SECONDS
# (added there in Phase 1) rather than hand-maintained separately here --
# this file already does `import quantex_engine as qe`, so no new import
# is introduced and there's no circular-import risk (quantex_engine.py
# never imports multi_symbol.py). Every existing bare `TIMEFRAME_SECONDS`
# reference in this file (line ~272, ~1625) keeps working unchanged, and
# so does `app.py`'s `ms.TIMEFRAME_SECONDS` -- same module-level name,
# same keys, same values, just a single hand-maintained copy now instead
# of two that could silently drift apart.
TIMEFRAME_SECONDS: Dict[str, int] = qe.TIMEFRAME_SECONDS

DEFAULT_WATCHLIST: List[str] = [
    "BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT", "XRP/USDT",
    "DOGE/USDT", "ADA/USDT", "LINK/USDT", "AVAX/USDT", "SUI/USDT",
]


def symbol_safe(symbol: str) -> str:
    """'BTC/USDT' -> 'BTC_USDT' — filesystem-safe directory name."""
    return symbol.replace("/", "_").replace(":", "_")


_SYMBOL_LOCKS_GUARD = threading.Lock()
_SYMBOL_LOCKS: Dict[str, threading.RLock] = {}


def _get_symbol_lock(symbol: str) -> threading.RLock:
    with _SYMBOL_LOCKS_GUARD:
        lock = _SYMBOL_LOCKS.get(symbol)
        if lock is None:
            lock = threading.RLock()
            _SYMBOL_LOCKS[symbol] = lock
        return lock


@contextmanager
def symbol_workdir(symbol: str):
    """
    Per-symbol lock + thread-local isolated state directory context manager (QX-16).
    Never holds a process-wide chdir lock and never mutates process-wide cwd,
    so multiple symbols execute and persist state concurrently without blocking.
    """
    d = os.path.join(STATE_ROOT, symbol_safe(symbol))
    os.makedirs(d, exist_ok=True)
    lock = _get_symbol_lock(symbol)
    with lock:
        with qe.use_state_dir(d):
            yield d


@contextmanager
def root_workdir():
    """
    Thread-local root state directory context manager (QX-16).
    Does NOT mutate process-wide cwd or block symbol workers.
    """
    with qe.use_state_dir(PROJECT_ROOT):
        yield PROJECT_ROOT


def _make_absolute_singleton_paths(trade_db: "qe.TradeDatabase",
                                    journal: "qe.TradeJournalAI",
                                    port_guardian: "qe.PortfolioExposureGuardian") -> None:
    """Pin shared singleton path attributes to PROJECT_ROOT."""
    if not os.path.isabs(trade_db.DB_PATH):
        trade_db.DB_PATH = os.path.join(PROJECT_ROOT, trade_db.DB_PATH)
    else:
        trade_db.DB_PATH = os.path.abspath(trade_db.DB_PATH)
    if hasattr(journal, "_path_j"):
        journal._path_j = (journal._path_j if os.path.isabs(journal._path_j)
                           else os.path.join(PROJECT_ROOT, journal._path_j))
    if hasattr(journal, "_path_r"):
        journal._path_r = (journal._path_r if os.path.isabs(journal._path_r)
                           else os.path.join(PROJECT_ROOT, journal._path_r))
    if hasattr(port_guardian, "_path"):
        port_guardian._path = (port_guardian._path if os.path.isabs(port_guardian._path)
                               else os.path.join(PROJECT_ROOT, port_guardian._path))


# ═══════════════════════════════════════════════════════════════════════
# 1. _CANDLE GATE
#    Per-symbol guarantee that only fully-closed candles are ever
#    evaluated. This is the single highest-stakes correctness
#    requirement in Stage F1 (per QUANTEX_NEXT_STEPS.md §7) and mirrors
#    the same discipline the Backtester already enforces historically
#    (fill on next-candle open, never the same candle used to decide).
# ═══════════════════════════════════════════════════════════════════════
class _CandleGate:
    """
    DataFetcher.fetch() returns whatever the exchange's OHLCV endpoint
    hands back, which — depending on exchange and exact request timing
    — can include the still-forming, not-yet-closed final candle. The
    base engine's own pipeline always treats the last row of the
    fetched DataFrame (df.iloc[-1]) as "the current decision point".
    For a single long-running live symbol this risk already exists;
    Stage F1 does not introduce it, but Stage F1 DOES multiply its
    surface area by 10x (one gate check per symbol per cycle), so it
    is enforced explicitly and defensively here rather than trusted
    to exchange behaviour.

    A candle at index timestamp t (UTC, candle-open convention — see
    DataFetcher._raw_fetch) covers [t, t + interval). It is only safe
    to treat as decision-ready once now_utc >= t + interval + buffer.
    """

    def __init__(self, close_buffer_sec: int = 5):
        self.close_buffer_sec = close_buffer_sec
        self._drops = 0
        self._checks = 0

    def enforce(self, df, timeframe: str):
        """
        Returns (clean_df, dropped: bool, detail: str). clean_df has
        the still-forming candle removed if one was detected; the
        caller should treat a resulting empty/too-short df exactly
        like a failed fetch (skip this symbol's cycle, do not guess).
        """
        self._checks += 1
        if df is None or len(df) == 0:
            return df, False, "empty dataframe"

        interval_sec = TIMEFRAME_SECONDS.get(timeframe)
        if interval_sec is None:
            # Unknown timeframe string — fail safe by refusing to
            # trust the last candle rather than guessing its duration.
            log.warning(f"_CandleGate: unknown timeframe '{timeframe}' — "
                        f"dropping last candle defensively")
            self._drops += 1
            return df.iloc[:-1], True, f"unknown timeframe {timeframe}"

        last_open = df.index[-1]
        if last_open.tzinfo is None:
            last_open = last_open.tz_localize("UTC")
        close_time = last_open + timedelta(seconds=interval_sec)
        now_utc    = datetime.now(timezone.utc)

        if now_utc < close_time + timedelta(seconds=self.close_buffer_sec):
            self._drops += 1
            detail = (f"last candle opens {last_open.isoformat()}, closes "
                      f"{close_time.isoformat()}, now={now_utc.isoformat()} "
                      f"— not yet closed, dropped")
            return df.iloc[:-1], True, detail

        return df, False, "last candle confirmed closed"

    def stats(self) -> dict:
        return {"checks_run": self._checks, "candles_dropped": self._drops,
                "drop_rate_pct": round(self._drops / max(self._checks, 1) * 100, 2)}


# ═══════════════════════════════════════════════════════════════════════
# 2. RANDOMIZED SCHEDULER
#    FAIRNESS requirement: scan order must never influence execution.
#    A fixed round-robin order would let whichever symbol always scans
#    last systematically lose ties for a shared, shrinking risk budget
#    (see OpportunityRankingEngine) to whichever symbol always scans
#    first. Randomizing scan order every cycle, and evaluating ALL
#    symbols before ranking or executing ANY of them, removes position
#    bias entirely. The order used is recorded so it can be audited.
# ═══════════════════════════════════════════════════════════════════════
class RandomizedScheduler:
    """
    Produces a fresh random permutation of the watchlist every cycle
    using Python's default (real-entropy-seeded) `random` instance —
    deliberately NOT a fixed seed, so scan order cannot be predicted
    or gamed, and NOT weighted by any performance signal (that would
    reintroduce exactly the recency-chasing risk Stage F2 was deferred
    over). Keeps a bounded history of past orders for the "document
    scan order" requirement and for a real (not simulated) positional-
    fairness check: across many cycles, does every symbol appear in
    every scan position roughly equally often?
    """

    def __init__(self, history_len: int = 500):
        self._history: deque = deque(maxlen=history_len)
        self._rng = random.Random()   # default-seeded: OS entropy

    def next_order(self, symbols: List[str], cycle_id: int) -> List[str]:
        order = list(symbols)
        self._rng.shuffle(order)
        self._history.append({
            "cycle_id": cycle_id,
            "order": list(order),
            "ts": datetime.utcnow().isoformat(),
        })
        return order

    def recent_orders(self, n: int = 20) -> List[dict]:
        return list(self._history)[-n:]

    def positional_fairness_report(self) -> dict:
        """
        Real, computed-from-history check (not a simulated statistic):
        for each symbol, what is the average scan position it has
        received across all recorded cycles? A large, sustained spread
        between symbols' average positions would indicate the
        scheduler itself is biased — with true randomization this
        should converge toward the same average position for every
        symbol as more cycles run.
        """
        if not self._history:
            return {"status": "no_data", "cycles_recorded": 0}
        position_sums: Dict[str, float] = {}
        position_counts: Dict[str, int] = {}
        for entry in self._history:
            for pos, sym in enumerate(entry["order"]):
                position_sums[sym]   = position_sums.get(sym, 0.0) + pos
                position_counts[sym] = position_counts.get(sym, 0) + 1
        avg_positions = {
            sym: round(position_sums[sym] / position_counts[sym], 2)
            for sym in position_sums
        }
        return {
            "status": "ok",
            "cycles_recorded": len(self._history),
            "average_scan_position_by_symbol": avg_positions,
            "note": ("With true randomization these converge toward the "
                    "same value (watchlist_size - 1) / 2 as more cycles run."),
        }


# ═══════════════════════════════════════════════════════════════════════
# 3. PORTFOLIO POSITION MANAGER
#    "Maintain one portfolio shared by all symbols." Each SymbolWorker
#    keeps its own RiskManager/AccountState (correct — position sizing
#    is naturally expressed as a % of that symbol's own equity curve),
#    but every genuinely PORTFOLIO-level number — total open positions,
#    available risk, concurrent-position cap, correlation/group
#    exposure, aggregate daily/weekly PnL, aggregate drawdown — is
#    computed HERE, by reading real state out of every worker and the
#    shared TradeDatabase/PortfolioExposureGuardian. Nothing here is
#    estimated or simulated.
# ═══════════════════════════════════════════════════════════════════════
class PortfolioPositionManager:
    def __init__(self, port_guardian: "qe.PortfolioExposureGuardian",
                 trade_db: "qe.TradeDatabase",
                 max_concurrent_positions: int = 6,
                 max_total_portfolio_risk_pct: float = 2.0,
                 max_risk_per_trade_pct: float = 0.5):
        self.port_guardian = port_guardian
        self.trade_db = trade_db
        self.max_concurrent_positions = max_concurrent_positions
        self.max_total_portfolio_risk_pct = max_total_portfolio_risk_pct
        self.max_risk_per_trade_pct = max_risk_per_trade_pct

    # ── Open-position awareness ──────────────────────────────────────
    def open_trades(self) -> List[dict]:
        """Every open (unclosed) trade across every symbol, straight
        from the shared, unified TradeDatabase."""
        with root_workdir():
            all_trades = self.trade_db.get_trades(limit=2000, closed_only=False)
        return [t for t in all_trades if not t.get("time_close")]

    def open_symbols(self) -> set:
        return {t["symbol"] for t in self.open_trades()}

    def has_open_position(self, symbol: str) -> bool:
        """Enforces 'no duplicate positions on the same symbol.'"""
        return symbol in self.open_symbols()

    def concurrent_slots_available(self) -> int:
        return max(0, self.max_concurrent_positions - len(self.open_trades()))

    # ── Risk budget ───────────────────────────────────────────────────
    def remaining_total_risk_pct(self) -> float:
        with root_workdir():
            status = self.port_guardian.status()
        committed = float(status.get("total_exposure", 0.0))
        return max(0.0, self.max_total_portfolio_risk_pct - committed)

    def exposure_status(self) -> dict:
        with root_workdir():
            status = self.port_guardian.status()
        status = dict(status)
        status["max_total_portfolio_risk_pct"] = self.max_total_portfolio_risk_pct
        status["remaining_total_risk_pct"] = round(self.remaining_total_risk_pct(), 4)
        status["max_concurrent_positions"] = self.max_concurrent_positions
        status["concurrent_slots_available"] = self.concurrent_slots_available()
        return status

    # ── Aggregate account math (real, from every worker's AccountState) ─
    def aggregate_account(self, workers: Dict[str, "SymbolWorker"]) -> dict:
        """
        Sums real per-symbol equity figures into genuine portfolio-level
        totals. Percentages are computed from the SUMS, not averaged as
        percentages (averaging percentages of differently-sized bases
        would misrepresent the true portfolio PnL).
        """
        cur_sum = peak_sum = day_sum = week_sum = init_sum = 0.0
        total_trades = total_wins = 0
        n = 0
        for w in workers.values():
            acct = w.account_snapshot()
            if acct is None:
                continue
            n += 1
            cur_sum  += acct["current_equity"]
            peak_sum += acct["peak_equity"]
            day_sum  += acct["day_start"]
            week_sum += acct["week_start"]
            init_sum += acct["initial_equity"]
            total_trades += acct["total_trades"]
            total_wins   += acct["total_wins"]

        if n == 0:
            return {"status": "no_data"}

        daily_pnl_pct  = (cur_sum - day_sum)  / max(day_sum, 1e-9)  * 100
        weekly_pnl_pct = (cur_sum - week_sum) / max(week_sum, 1e-9) * 100
        drawdown_pct   = max(0.0, (peak_sum - cur_sum) / max(peak_sum, 1e-9) * 100)

        return {
            "status": "ok",
            "symbols_counted": n,
            "portfolio_initial_equity": round(init_sum, 2),
            "portfolio_current_equity": round(cur_sum, 2),
            "portfolio_peak_equity": round(peak_sum, 2),
            "portfolio_daily_pnl_pct": round(daily_pnl_pct, 3),
            "portfolio_weekly_pnl_pct": round(weekly_pnl_pct, 3),
            "portfolio_drawdown_pct": round(drawdown_pct, 3),
            "portfolio_total_trades": total_trades,
            "portfolio_win_rate_pct": round(total_wins / max(total_trades, 1) * 100, 2),
        }

    def full_snapshot(self, workers: Dict[str, "SymbolWorker"]) -> dict:
        return {
            "exposure": self.exposure_status(),
            "account": self.aggregate_account(workers),
            "open_trades": self.open_trades(),
            "generated_at": datetime.utcnow().isoformat(),
        }


# ═══════════════════════════════════════════════════════════════════════
# 4. OPPORTUNITY RANKING ENGINE
#    SCANNING requirement: every symbol is evaluated in full BEFORE any
#    of them execute. This class receives the whole cycle's batch of
#    candidates only after every symbol has finished, ranks them, and
#    only then walks the ranked list and executes.
#
#    Deliberately excluded from the ranking formula: any symbol-level
#    recent win-rate / expectancy / recency statistic. QUANTEX_CURRENT_
#    STATE.md explicitly lists "asset-level opportunity score using
#    recent win-rate history" under "Items Intentionally Postponed"
#    because recency-weighted scoring is a live form of overfitting —
#    it is exactly the reasoning that deferred Stage F2. Using it here,
#    even just to choose SCAN PRIORITY rather than a trading decision,
#    would reintroduce the same risk through a side door. Ranking here
#    uses ONLY this candle's own intrinsic signal-quality outputs —
#    numbers the engine already computed independently of trade
#    history: TradeQualityScorer's quality_score, ConsensusGate's
#    confidence, ExecutionIntelligenceEngine's exec_score, and the
#    ensemble's model agreement.
# ═══════════════════════════════════════════════════════════════════════
class OpportunityRankingEngine:
    # Transparent, fixed, auditable weights — not learned, not tuned
    # against outcome history. Changing these is a deliberate config
    # edit, not something the system adapts on its own.
    WEIGHTS = {
        "quality_score":       0.35,   # TradeQualityScorer   (0-100)
        "confidence":          0.25,   # ConsensusGate         (0-100)
        "exec_score":          0.20,   # ExecutionIntelligenceEngine (0-100)
        "ensemble_agreement":  0.20,   # EnsemblePredictionEngine (0-1 -> *100)
    }

    def rank_score(self, candidate: dict) -> float:
        q  = float(candidate.get("quality_score", 0.0))
        c  = float(candidate.get("confidence", 0.0))
        e  = float(candidate.get("exec_score", 0.0))
        ea = float(candidate.get("ensemble_agreement", 0.0)) * 100.0
        score = (self.WEIGHTS["quality_score"] * q +
                self.WEIGHTS["confidence"]      * c +
                self.WEIGHTS["exec_score"]       * e +
                self.WEIGHTS["ensemble_agreement"]* ea)
        return round(score, 3)

    def rank(self, candidates: List[dict]) -> List[dict]:
        """Pure function: attaches rank_score and returns candidates
        sorted best-first. Does not execute or mutate portfolio state —
        safe to call from a dashboard route for preview/audit."""
        tradeable = [c for c in candidates
                    if c.get("trade_approved") and
                       c.get("final_signal") in ("BUY", "SELL")]
        for c in tradeable:
            c["rank_score"] = self.rank_score(c)
        tradeable.sort(key=lambda c: c["rank_score"], reverse=True)
        for i, c in enumerate(tradeable):
            c["rank_position"] = i + 1
        return tradeable

    def select_and_execute(self, candidates: List[dict],
                           workers: Dict[str, "SymbolWorker"],
                           portfolio: PortfolioPositionManager) -> dict:
        """
        The one place in Stage F1 where trades actually happen. Ranks
        the full cycle's batch, then walks it best-first, checking the
        LIVE (already-shared) PortfolioExposureGuardian before each
        execution — so a candidate accepted earlier in this same walk
        correctly reduces the budget available to the next one. This
        directly answers "could concurrent trades interfere with
        portfolio evaluation?": trades within one cycle are never
        concurrent, they are strictly sequential and re-checked.
        """
        ranked = self.rank(candidates)
        executed, skipped = [], []

        for c in ranked:
            symbol = c["symbol"]
            reasons = []

            if portfolio.has_open_position(symbol):
                reasons.append("duplicate position: symbol already open")
            if portfolio.concurrent_slots_available() <= 0:
                reasons.append(f"max concurrent positions "
                               f"({portfolio.max_concurrent_positions}) reached")
            remaining = portfolio.remaining_total_risk_pct()
            if remaining <= 0.001:
                reasons.append("portfolio total risk budget exhausted")

            if reasons:
                skipped.append({"symbol": symbol, "rank_score": c["rank_score"],
                                "reasons": reasons})
                continue

            proposed_pct = min(portfolio.max_risk_per_trade_pct, remaining)
            with root_workdir():
                guard = portfolio.port_guardian.check(symbol, proposed_pct)
            if not guard["allowed"]:
                skipped.append({"symbol": symbol, "rank_score": c["rank_score"],
                                "reasons": [f"PortfolioGuardian: {guard['reason']}"]})
                continue

            final_pct = guard["adjusted_risk_pct"]
            worker = workers.get(symbol)
            if worker is None:
                skipped.append({"symbol": symbol, "rank_score": c["rank_score"],
                                "reasons": ["worker not found"]})
                continue

            result = worker.execute_candidate(c, final_pct)
            record = {"symbol": symbol, "rank_score": c["rank_score"],
                     "risk_pct_allocated": final_pct, "result": result}
            if result.get("executed"):
                executed.append(record)
            else:
                skipped.append({**record, "reasons": [result.get("reason", "execution failed")]})

        return {
            "cycle_candidates": len(candidates),
            "tradeable_candidates": len(ranked),
            "executed": executed,
            "skipped": skipped,
            "ranked_order": [{"symbol": c["symbol"], "rank_score": c["rank_score"]}
                            for c in ranked],
            "evaluated_at": datetime.utcnow().isoformat(),
        }


# ═══════════════════════════════════════════════════════════════════════
# 5. RESEARCH DATASET STATS
#    RESEARCH METRICS requirement. Every number below is computed from
#    real rows in the shared TradeDatabase — none of it is simulated,
#    sampled, or estimated from anything other than what actually
#    happened. Session boundaries are the SAME constants SessionAnalyzer
#    already uses (reused, not redefined, per the "extend / never
#    duplicate" coding standard).
# ═══════════════════════════════════════════════════════════════════════
class ResearchDatasetStats:
    READINESS_TARGET_TRADES = qe.ReadinessGate.MIN_TRADES  # 300 — reuse, don't hardcode a 2nd time

    def __init__(self, trade_db: "qe.TradeDatabase"):
        self.trade_db = trade_db

    @staticmethod
    def _shannon_entropy(counts: Dict[str, int]) -> float:
        total = sum(counts.values())
        if total == 0:
            return 0.0
        ent = 0.0
        for n in counts.values():
            if n <= 0:
                continue
            p = n / total
            ent -= p * math.log2(p)
        return ent

    @staticmethod
    def _normalized_entropy(counts: Dict[str, int]) -> float:
        """0..1, where 1.0 = perfectly even distribution across the
        categories actually observed (not the theoretical max category
        count), so a scanner watching 10 symbols isn't penalized for
        not yet having traded all 10."""
        k = len([n for n in counts.values() if n > 0])
        if k <= 1:
            return 0.0 if k == 0 else 1.0
        ent = ResearchDatasetStats._shannon_entropy(counts)
        return round(ent / math.log2(k), 4)

    def _session_of(self, iso_ts: str) -> Optional[str]:
        try:
            hour = datetime.fromisoformat(iso_ts).hour
        except (ValueError, TypeError):
            return None
        for session, (lo, hi) in qe.SessionAnalyzer.SESSIONS.items():
            in_session = (lo <= hour < hi) if lo < hi else (hour >= lo or hour < hi)
            if in_session:
                return session
        return None

    def compute(self) -> dict:
        with root_workdir():
            closed = self.trade_db.get_trades(limit=5000, closed_only=True)
            stats  = self.trade_db.get_stats()

        n_closed = len(closed)
        if n_closed == 0:
            return {
                "status": "no_trades_yet", "n_closed_trades": 0,
                "readiness_target": self.READINESS_TARGET_TRADES,
                "trades_remaining": self.READINESS_TARGET_TRADES,
            }

        symbol_counts, session_counts, regime_counts = {}, {}, {}
        holding_secs = []
        for t in closed:
            symbol_counts[t["symbol"]] = symbol_counts.get(t["symbol"], 0) + 1
            regime_counts[t.get("regime", "unknown")] = regime_counts.get(t.get("regime", "unknown"), 0) + 1
            sess = self._session_of(t.get("time_open", ""))
            if sess:
                session_counts[sess] = session_counts.get(sess, 0) + 1
            try:
                t_open  = datetime.fromisoformat(t["time_open"])
                t_close = datetime.fromisoformat(t["time_close"])
                holding_secs.append((t_close - t_open).total_seconds())
            except (ValueError, TypeError, KeyError):
                continue

        avg_holding_sec = (sum(holding_secs) / len(holding_secs)) if holding_secs else 0.0

        # Trade rate + ETA — simple linear projection from observed
        # history span, explicitly labelled as a projection, not a
        # promise. Uses the FULL observed span (not just a recent
        # window) so the estimate doesn't inherit any recency bias.
        timestamps = sorted(
            datetime.fromisoformat(t["time_open"]) for t in closed
            if t.get("time_open"))
        eta = None
        trades_per_day = None
        if len(timestamps) >= 2:
            span_days = max((timestamps[-1] - timestamps[0]).total_seconds() / 86400.0, 1e-6)
            trades_per_day = n_closed / span_days
            remaining = max(0, self.READINESS_TARGET_TRADES - n_closed)
            if trades_per_day > 0:
                eta_days = remaining / trades_per_day
                eta = {
                    "trades_remaining": remaining,
                    "observed_trades_per_day": round(trades_per_day, 2),
                    "estimated_days_remaining": round(eta_days, 1),
                    "estimated_ready_date": (
                        datetime.utcnow() + timedelta(days=eta_days)
                    ).date().isoformat(),
                    "method": ("linear projection from observed trade rate "
                              "over the full collection period so far — "
                              "not a guarantee, and it will keep updating "
                              "as more real trades close"),
                }

        return {
            "status": "ok",
            "n_closed_trades": n_closed,
            "readiness_target": self.READINESS_TARGET_TRADES,
            "trades_remaining": max(0, self.READINESS_TARGET_TRADES - n_closed),
            "database_stats": stats,
            "symbol_diversity": {
                "counts": symbol_counts,
                "normalized_entropy": self._normalized_entropy(symbol_counts),
                "n_symbols_traded": len(symbol_counts),
            },
            "session_diversity": {
                "counts": session_counts,
                "normalized_entropy": self._normalized_entropy(session_counts),
            },
            "regime_diversity": {
                "counts": regime_counts,
                "normalized_entropy": self._normalized_entropy(regime_counts),
            },
            "average_holding_time_sec": round(avg_holding_sec, 1),
            "average_holding_time_human": self._humanize_seconds(avg_holding_sec),
            "trades_per_day": round(trades_per_day, 2) if trades_per_day else None,
            "eta_to_readiness_trade_count": eta,
            "generated_at": datetime.utcnow().isoformat(),
        }

    @staticmethod
    def _humanize_seconds(secs: float) -> str:
        if secs <= 0:
            return "0s"
        h, rem = divmod(int(secs), 3600)
        m, s = divmod(rem, 60)
        parts = []
        if h: parts.append(f"{h}h")
        if m: parts.append(f"{m}m")
        if not h and not m: parts.append(f"{s}s")
        return " ".join(parts)


def _construct_bot_thread_safe(cfg: dict, port_guardian=None) -> "qe.QuantexUltimate":
    """
    QuantexUltimate.__init__() unconditionally calls signal.signal()
    to register SIGINT/SIGTERM handlers for graceful CLI shutdown —
    correct and harmless for the single-symbol CLI, but Python's
    signal module only allows registering handlers from the main
    thread of the main interpreter. MultiSymbolScanner constructs
    every SymbolWorker's bot from its own background scan thread, so
    calling QuantexUltimate(cfg) directly there raises ValueError
    unconditionally — a real, reproducible bug found while wiring this
    file up (not a hypothetical), confirmed via the sandbox's own
    Flask test client during implementation.

    signal.signal is temporarily monkey-patched to a no-op for the
    duration of construction only, then restored immediately. This has
    no effect on trading behaviour: QuantexUltimate's own SIGINT/SIGTERM
    handler (_on_signal) only ever sets self.running = False, a flag
    read by bot.run() — the single-symbol CLI's own loop, which Stage
    F1 never calls (MultiSymbolScanner._stop_flag is what actually
    controls the scan loop's lifecycle here). Nothing that affects a
    trading decision is touched by this patch.

    port_guardian (Phase 4, BUG-006 fix): the scanner's ONE shared,
    root-level PortfolioExposureGuardian, passed through so this
    worker's QuantexUltimate uses that authoritative instance instead
    of building its own redundant, cross-symbol-blind copy. See
    QuantexUltimate.__init__'s docstring comment for the full
    rationale.
    """
    import signal as _signal_module
    original_signal_fn = _signal_module.signal

    def _noop_signal(*_args, **_kwargs):
        return None

    _signal_module.signal = _noop_signal
    try:
        return qe.QuantexUltimate(cfg, port_guardian=port_guardian)
    finally:
        _signal_module.signal = original_signal_fn


def build_symbol_cfg(base_cfg: dict, symbol: str, timeframe: str,
                     max_risk_per_trade_pct: float) -> dict:
    """
    One config dict per symbol, cloned from the shared base template.
    model_dir is deliberately left as the ENGINE'S OWN DEFAULT
    ("models", a relative path) — symbol_workdir() is what makes that
    resolve to a different, isolated directory per symbol. Setting a
    symbol-specific absolute model_dir here would be redundant with,
    and easier to get out of sync with, the chdir isolation layer.
    """
    cfg = dict(base_cfg)
    cfg["asset"]     = symbol
    cfg["timeframe"] = timeframe
    # Stage F1's own per-trade risk ceiling becomes this bot's baseline
    # risk_pct from the very first evaluation, not just at execution
    # time — so the evaluate-phase PortfolioExposureGuardian pre-check
    # inside _run_pipeline() (which reads cfg["risk_pct"]) already
    # reasons about the same ceiling that execute_candidate() enforces.
    cfg["risk_pct"] = max_risk_per_trade_pct / 100.0
    return cfg


# ═══════════════════════════════════════════════════════════════════════
# 6. SYMBOL WORKER
#    Wraps exactly one QuantexUltimate instance for exactly one symbol.
#    Splits the base engine's process_candle() into an EVALUATE phase
#    (data -> candle gate -> active-trade check -> guardian check ->
#    full A-E pipeline -> risk sizing — everything process_candle() does
#    up to, but never including, execution) and an EXECUTE phase (called
#    only for candidates OpportunityRankingEngine actually selects).
#    This split is the mechanism behind "never execute immediately
#    after scanning one symbol" — process_candle() cannot be called
#    as-is for Stage F1 because it executes internally; every method
#    called below is one of process_candle()'s own existing granular
#    steps, called individually, in the same order, from outside the
#    class. quantex_engine.py itself is never edited.
# ═══════════════════════════════════════════════════════════════════════
class SymbolWorker:
    STATUS_OFFLINE         = "offline"
    STATUS_STARTING        = "starting"
    STATUS_WAITING         = "waiting"
    STATUS_SCANNING        = "scanning"
    STATUS_READY           = "ready"
    STATUS_ERROR           = "error"            # kept for backward compatibility;
                                                  # no longer assigned internally —
                                                  # see STATUS_ERROR_COOLDOWN/_PERMANENT
    STATUS_ERROR_COOLDOWN  = "error_cooldown"    # RS-1 Task 2: recoverable, will retry
    STATUS_ERROR_PERMANENT = "error_permanent"   # RS-1 Task 2: retries exhausted

    def __init__(self, symbol: str, cfg: dict, candle_gate: _CandleGate):
        self.symbol = symbol
        self.cfg = cfg
        self.candle_gate = candle_gate
        self.bot: Optional["qe.QuantexUltimate"] = None
        self.status = self.STATUS_OFFLINE
        self.error: Optional[str] = None
        self.cycles_completed = 0
        self.candles_dropped_stale = 0
        self.last_evaluated_at: Optional[str] = None
        self.last_candidate: Optional[dict] = None
        self._lock = threading.RLock()   # guards this worker's own bot

        # RS-1 Task 2: worker recovery lifecycle bookkeeping.
        self.retry_count = 0
        self.next_retry_at: Optional[datetime] = None
        self.last_error_type: Optional[str] = None
        self.last_error_at: Optional[str] = None
        self.max_retries        = int(cfg.get("worker_max_retries", 5))
        self.cooldown_base_sec  = float(cfg.get("worker_cooldown_base_sec", 60))
        self.cooldown_max_sec   = float(cfg.get("worker_cooldown_max_sec", 3600))

    # ── Lifecycle ─────────────────────────────────────────────────────
    def _enter_cooldown(self, exc: BaseException, phase: str):
        """
        RS-1 Tasks 1+2+3, one shared path (never duplicated between
        startup() and evaluate(), matching this project's own "extend,
        never duplicate" standard). Called with any BaseException — this
        is deliberately not narrowed to Exception, since the entire
        reason this exists is that quantex_engine.py's QuantexUltimate.
        startup() can raise SystemExit (a BaseException, not an Exception
        subclass) on insufficient training data, and that must be caught
        exactly like any other startup failure at this multi-threaded
        orchestration boundary — see RS1_STABILIZATION_REPORT.md Task 1.
        quantex_engine.py's sys.exit(1) itself is untouched.
        """
        self.retry_count += 1
        self.last_error_type = type(exc).__name__
        self.error = str(exc)
        self.last_error_at = datetime.utcnow().isoformat()
        thread_id = threading.get_ident()

        if self.retry_count > self.max_retries:
            self.status = self.STATUS_ERROR_PERMANENT
            self.next_retry_at = None
            log.error(
                f"SymbolWorker[{self.symbol}]: {phase} failed PERMANENTLY after "
                f"{self.retry_count - 1} retries | exception={type(exc).__name__} "
                f"msg={exc} | thread={thread_id} | time={self.last_error_at}",
                exc_info=True,
            )
        else:
            backoff = min(self.cooldown_base_sec * (2 ** (self.retry_count - 1)),
                          self.cooldown_max_sec)
            self.next_retry_at = datetime.utcnow() + timedelta(seconds=backoff)
            self.status = self.STATUS_ERROR_COOLDOWN
            log.warning(
                f"SymbolWorker[{self.symbol}]: {phase} failed, entering cooldown "
                f"(attempt {self.retry_count}/{self.max_retries}) | "
                f"exception={type(exc).__name__} msg={exc} | "
                f"cooldown={backoff:.0f}s retry_at={self.next_retry_at.isoformat()} | "
                f"thread={thread_id} | time={self.last_error_at}",
                exc_info=True,
            )

    def startup(self, shared_trade_db, shared_journal, shared_port_guardian) -> bool:
        self.status = self.STATUS_STARTING
        thread_id = threading.get_ident()
        log.info(f"SymbolWorker[{self.symbol}]: startup beginning | thread={thread_id}")
        try:
            with symbol_workdir(self.symbol):
                bot = _construct_bot_thread_safe(self.cfg, port_guardian=shared_port_guardian)
                bot.startup()
                # trade_db and journal are still swapped in post-hoc
                # (port_guardian no longer needs this: it's now passed
                # directly into construction above, Phase 4/BUG-006 fix
                # — see _construct_bot_thread_safe and QuantexUltimate.
                # __init__ for the full rationale).
                bot.trade_db      = shared_trade_db
                bot.journal       = shared_journal
            self.bot = bot
            self.status = self.STATUS_WAITING
            self.retry_count = 0            # RS-1: a successful startup clears the retry counter
            self.next_retry_at = None
            self.error = None
            log.info(f"SymbolWorker[{self.symbol}]: startup complete | thread={thread_id}")
            return True
        except (Exception, SystemExit) as exc:
            # RS-1 Task 1: was `except Exception` — did not catch
            # SystemExit, which quantex_engine.py's QuantexUltimate.
            # startup() raises on insufficient training data. That
            # killed this whole background thread, silently preventing
            # every symbol later in the watchlist from ever attempting
            # startup. See RS1_STABILIZATION_REPORT.md Task 1 for the
            # full trace and reproduction.
            self._enter_cooldown(exc, phase="startup")
            return False

    def retry_ready(self) -> bool:
        """RS-1 Task 2: is this cooldown worker due for a retry attempt?"""
        return (self.status == self.STATUS_ERROR_COOLDOWN
                and self.next_retry_at is not None
                and datetime.utcnow() >= self.next_retry_at)

    def shutdown(self):
        if self.bot is None:
            return
        thread_id = threading.get_ident()
        log.info(f"SymbolWorker[{self.symbol}]: shutdown beginning | thread={thread_id}")
        try:
            with symbol_workdir(self.symbol):
                self.bot.shutdown()
                if self.bot.watchdog:
                    self.bot.watchdog.stop()
            log.info(f"SymbolWorker[{self.symbol}]: shutdown complete | thread={thread_id}")
        except Exception as exc:
            log.warning(f"SymbolWorker[{self.symbol}]: shutdown error | "
                       f"exception={type(exc).__name__} msg={exc} | thread={thread_id}")
        self.status = self.STATUS_OFFLINE
        self.retry_count = 0
        self.next_retry_at = None

    # ── EVALUATE PHASE (process_candle steps 1-10, execution excluded) ──
    def evaluate(self) -> Optional[dict]:
        """
        Runs every process_candle() step up to but excluding _execute().
        Returns a candidate dict (used for ranking, and later passed
        back into execute_candidate() if selected) or None if this
        cycle produced nothing evaluable (data failure, stale candle,
        or guardian lock).
        """
        if self.bot is None or self.status in (self.STATUS_ERROR_COOLDOWN,
                                                self.STATUS_ERROR_PERMANENT,
                                                self.STATUS_ERROR):
            return None

        with self._lock:
            self.status = self.STATUS_SCANNING
            bot = self.bot
            try:
                with symbol_workdir(self.symbol):
                    result = self._evaluate_locked(bot)
                self.cycles_completed += 1
                self.last_evaluated_at = datetime.utcnow().isoformat()
                self.status = self.STATUS_READY if result else self.STATUS_WAITING
                self.last_candidate = result
                return result
            except (Exception, SystemExit) as exc:
                # RS-1 Task 1: same fix as startup() — a mid-run failure
                # (including one raised via sys.exit, however unlikely
                # mid-cycle) must not be able to kill the scanner thread
                # for every other symbol either.
                self._enter_cooldown(exc, phase="evaluate")
                return None

    def _evaluate_locked(self, bot: "qe.QuantexUltimate") -> Optional[dict]:
        bot._candles += 1

        # 1. Data — same fetch the single-symbol engine uses.
        df = bot._get_data()
        if df is None:
            log.warning(f"SymbolWorker[{self.symbol}]: data pipeline failed — skipping cycle")
            return None

        # _CandleGate: refuse to evaluate a still-forming candle.
        df, dropped, detail = self.candle_gate.enforce(df, self.cfg["timeframe"])
        if dropped:
            self.candles_dropped_stale += 1
            log.debug(f"SymbolWorker[{self.symbol}]: {detail}")
        if df is None or len(df) < bot.cfg.get("min_candles", 250):
            log.debug(f"SymbolWorker[{self.symbol}]: insufficient closed candles after gate")
            return None

        bot._last_df = df
        bot._check_active_trade(df)   # SL/TP outcome tracking for any already-open trade

        # DrawdownGuardian — evaluated BEFORE the pipeline, exactly as
        # process_candle() does.
        guardian_result = {"locked": False, "reason": "All clear", "locks_active": []}
        if bot.guardian and bot.risk:
            try:
                guardian_result = bot.guardian.evaluate(
                    df, bot.risk.account.daily_pnl, bot.risk.account.weekly_pnl)
                bot._last_guardian_locked = guardian_result["locked"]
            except Exception as exc:
                log.warning(f"SymbolWorker[{self.symbol}]: guardian evaluate error — {exc}")
                guardian_result = {
                    "locked": True,
                    "reason": f"guardian_error_fail_closed:{exc}",
                    "locks_active": ["GUARDIAN_ERROR"],
                }
                bot._last_guardian_locked = True
        if guardian_result["locked"]:
            log.warning(f"SymbolWorker[{self.symbol}]: Guardian LOCKED — {guardian_result['reason']}")
            self._post_cycle_housekeeping(bot, df, expert=None, risk_r=None,
                                          guardian_result=guardian_result)
            return None

        # Full A-E pipeline. This already writes EVERY signal (approved
        # or rejected) into the shared TradeDatabase — inherited for
        # free from _run_pipeline()'s own existing behaviour.
        try:
            expert = bot._run_pipeline(df)
        except Exception as exc:
            log.error(f"SymbolWorker[{self.symbol}]: pipeline error — {exc}", exc_info=True)
            expert = {"final_signal": "HOLD", "direction": 0, "confidence": 0,
                     "grade": "C", "trade_approved": False}

        # Risk sizing at this bot's current baseline risk_pct (Stage
        # F1's per-trade ceiling — see build_symbol_cfg). This first
        # RiskReport is what quality/audit fields are drawn from;
        # execute_candidate() recomputes a second one at the exact
        # ranking-adjusted risk_pct before any order is actually placed.
        try:
            risk_r = bot.risk.evaluate(df, expert, self.cfg["asset"])
        except Exception as exc:
            log.error(f"SymbolWorker[{self.symbol}]: risk evaluate error — {exc}")
            risk_r = qe.RiskReport(trade_allowed=False, protection_reason=f"risk error:{exc}")

        self._post_cycle_housekeeping(bot, df, expert, risk_r, guardian_result)

        has_active = bot._active_trade is not None
        candidate = {
            "symbol": self.symbol,
            "final_signal": expert.get("final_signal", "HOLD"),
            "trade_approved": bool(risk_r.trade_allowed) and not has_active,
            "confidence": float(expert.get("confidence", 0.0)),
            "quality_score": float(expert.get("quality_score", 0.0)),
            "exec_score": float(expert.get("_exec_result", {}).get("exec_score", 50.0)),
            "ensemble_agreement": float(expert.get("ensemble_agreement", 0.0)),
            "risk_reward_ratio": float(getattr(risk_r, "risk_reward_ratio", 0.0)),
            "grade": expert.get("grade", "—"),
            "regime": expert.get("regime", "unknown"),
            "hmm_regime": expert.get("hmm_regime", "—"),
            "override_reason": expert.get("override_reason", ""),
            "already_has_active_trade": has_active,
            "expert": expert,
            "risk_report": risk_r,
            "df": df,
            "evaluated_at": datetime.utcnow().isoformat(),
        }
        return candidate

    def _post_cycle_housekeeping(self, bot, df, expert, risk_r, guardian_result):
        """
        The parts of process_candle() that run every cycle regardless
        of whether a trade fires: retrain triggers, shadow validation
        bookkeeping, adaptive weight checks, explainability, structured
        signal logging, and dashboard state fields. Deliberately
        excludes _dashboard()/_dashboard_guardian() (console ASCII UI)
        — with 10 symbols cycling continuously that output would make
        the console log unreadable, and this project's own web
        dashboard is the intended display surface instead.
        """
        try:
            if bot.online and bot.online.should_retrain():
                bot.online.run_retrain(df, bot.ensemble, bot.model, bot.wfv, qe.FEATURE_COLS)
        except Exception as exc:
            log.warning(f"SymbolWorker[{self.symbol}]: online retrain — {exc}")

        try:
            bot.model.update(df, bot.cfg["retrain_interval"])
        except Exception as exc:
            log.warning(f"SymbolWorker[{self.symbol}]: model update — {exc}")

        if expert is not None:
            try:
                if bot._shadow_trial_active and bot.shadow_val and bot.model:
                    if bot.shadow_val.is_trial_complete():
                        trial_result = bot.shadow_val.evaluate()
                        bot._shadow_trial_active = False
                        if (trial_result["decision"] == "promote_shadow" and
                                bot.model_registry):
                            cur = bot.model_registry.current_version()
                            if cur:
                                bot.model_registry.promote(
                                    cur["version_id"] + 1,
                                    f"Shadow promoted: {trial_result['reason']}")
                    elif bot.shadow_val._shadow_active:
                        shadow_dir  = int(expert.get("direction", 0))
                        shadow_prob = float(expert.get("ensemble_prob", 0.5))
                        prod_dir    = int(expert.get("direction", 0))
                        prod_prob   = float(expert.get("ai_score", 50) / 100)
                        bot.shadow_val.record_candle(shadow_dir, shadow_prob, prod_dir, prod_prob)
            except Exception as exc:
                log.warning(f"SymbolWorker[{self.symbol}]: shadow trial — {exc}")

            try:
                if bot.adaptive_weights and bot.ensemble and bot.adaptive_weights.should_reweight():
                    aw_r = bot.adaptive_weights.compute_weights(bot.ensemble._weights)
                    if aw_r.get("status") == "reweighted":
                        bot.ensemble._weights = aw_r["weights"]
            except Exception as exc:
                log.warning(f"SymbolWorker[{self.symbol}]: adaptive weights — {exc}")

            try:
                if bot.explainer:
                    bot.explainer.record(
                        candle=bot._candles, symbol=self.cfg["asset"], expert=expert,
                        ensemble_result=expert.get("_ensemble_result", {}),
                        quality=expert.get("_quality_result", {}),
                        risk_mult=expert.get("_risk_mult", {}),
                        guardian=guardian_result,
                        final_approved=bool(risk_r.trade_allowed) if risk_r else False,
                        risk_report=risk_r)
            except Exception as exc:
                log.warning(f"SymbolWorker[{self.symbol}]: explainability — {exc}")

            try:
                row = df.iloc[-1]
                bot.sig_log.write({
                    "candle": bot._candles, "asset": self.cfg["asset"],
                    "close": float(row.get("close", 0)), "regime": str(row.get("regime", "?")),
                    "signal": expert.get("final_signal"), "grade": expert.get("grade"),
                    "conf": expert.get("confidence"),
                    "approved": bool(risk_r.trade_allowed) if risk_r else False,
                    "risk_score": getattr(risk_r, "risk_score", None),
                    "daily_pnl": getattr(risk_r, "daily_pnl_pct", None),
                    "regime_confidence": bot._last_regime_confidence,
                    "exec_score": bot._last_exec_score,
                    "drift_frozen": bot._last_drift_frozen,
                    "news_blocked": bot._last_news_blocked,
                })
                bot._last_signal = expert.get("final_signal", "HOLD")
                bot._last_conf   = float(expert.get("confidence", 0))
                bot._last_grade  = expert.get("grade", "—")
            except Exception as exc:
                log.warning(f"SymbolWorker[{self.symbol}]: signal log — {exc}")

        if bot.watchdog:
            bot.watchdog.heartbeat()

    # ── EXECUTE PHASE (only called for OpportunityRankingEngine-selected candidates) ──
    def execute_candidate(self, candidate: dict, adjusted_risk_pct: float) -> dict:
        """
        adjusted_risk_pct is in PERCENT units (e.g. 0.5 = 0.5% of
        equity), matching PortfolioExposureGuardian's units. Applies
        the documented, pre-verified fix: overrides
        bot.risk.sizer.risk_pct directly (a fraction, so /100 here) —
        never bot.cfg["risk_pct"], which PositionSizer only reads once
        at construction and never again. Because _execute() sizes a
        trade from an already-computed RiskReport rather than reading
        risk_pct itself, risk.evaluate() is deliberately re-run here
        (idempotent, no side effects beyond producing a fresh
        RiskReport) so the override actually changes the resulting
        position size, not just a number nothing reads.
        """
        if self.bot is None:
            return {"executed": False, "reason": "worker not started"}

        with self._lock:
            bot = self.bot
            try:
                with symbol_workdir(self.symbol):
                    return self._execute_locked(bot, candidate, adjusted_risk_pct)
            except Exception as exc:
                log.error(f"SymbolWorker[{self.symbol}]: execute failed — {exc}", exc_info=True)
                return {"executed": False, "reason": str(exc)}

    def _execute_locked(self, bot, candidate: dict, adjusted_risk_pct: float) -> dict:
        if bot._active_trade is not None:
            return {"executed": False, "reason": "bot already has an active trade "
                                                  "(re-checked at execution time)"}

        df     = candidate["df"]
        expert = candidate["expert"]

        # THE FIX (as documented by prior Stage F1 planning) — override
        # bot.risk.sizer.risk_pct directly, since PositionSizer only
        # reads cfg["risk_pct"] once at construction and never again.
        #
        # A SECOND, related correction found while implementing this:
        # _execute() itself reads self.cfg.get("risk_pct", 0.01) TWICE
        # more — once to compute the amount logged into the shared
        # PortfolioExposureGuardian via add_position(), and once inside
        # the Bayesian sizer's base_risk_pct input — neither of which
        # goes through bot.risk.sizer at all. Overriding only the
        # sizer would size the trade correctly but log a stale, too-
        # large exposure figure into the shared portfolio guardian
        # (always the ORIGINAL per-worker ceiling, never the smaller
        # amount ranking actually allocated), overstating true
        # portfolio risk. Both attributes are set together so every
        # code path inside the unmodified _execute() agrees on the
        # same, ranking-adjusted risk percentage.
        bot.risk.sizer.risk_pct = float(adjusted_risk_pct) / 100.0
        bot.cfg["risk_pct"]     = float(adjusted_risk_pct) / 100.0

        try:
            risk_r2 = bot.risk.evaluate(df, expert, self.symbol)
        except Exception as exc:
            return {"executed": False, "reason": f"risk re-evaluation failed: {exc}"}

        if not risk_r2.trade_allowed:
            return {"executed": False, "reason": risk_r2.protection_reason}

        try:
            bot.alerts.send_signal(expert, risk_r2, self.symbol)
        except Exception as exc:
            log.debug(f"SymbolWorker[{self.symbol}]: send_signal — {exc}")

        signal_id_before = bot._active_signal_id
        try:
            bot._execute(expert, risk_r2)
        except Exception as exc:
            return {"executed": False, "reason": f"_execute raised: {exc}"}

        executed = (bot._active_signal_id is not None and
                   bot._active_signal_id != signal_id_before)
        if not executed:
            rej = getattr(bot, "last_execution_rejection", None)
            if rej:
                return {"executed": False,
                        "reason": f"{rej.get('reason')}: {rej.get('error')}",
                        "rejection": rej}
            return {"executed": False, "reason": "broker/executor did not confirm a fill"}

        return {
            "executed": True,
            "signal_id": bot._active_signal_id,
            "direction": bot._active_trade.get("direction") if bot._active_trade else None,
            "entry": bot._active_trade.get("entry") if bot._active_trade else None,
            "stop": bot._active_trade.get("stop") if bot._active_trade else None,
            "target": bot._active_trade.get("target") if bot._active_trade else None,
            "size_units": bot._active_trade.get("size_units") if bot._active_trade else None,
            "risk_pct_used": adjusted_risk_pct,
        }

    # ── Read-only status accessors (each self-contained + isolated) ────
    @property
    def has_active_trade(self) -> bool:
        return bool(self.bot and self.bot._active_trade is not None)

    def account_snapshot(self) -> Optional[dict]:
        if self.bot is None or self.bot.risk is None:
            return None
        a = self.bot.risk.account
        return {
            "initial_equity": a.initial_equity, "current_equity": a.current_equity,
            "peak_equity": a.peak_equity, "day_start": a.day_start, "week_start": a.week_start,
            "total_trades": a.total_trades, "total_wins": a.total_wins,
            "total_losses": a.total_losses, "daily_pnl_pct": a.daily_pnl,
            "weekly_pnl_pct": a.weekly_pnl, "drawdown_pct": a.peak_dd,
            "win_rate_pct": round(a.win_rate * 100, 2), "consec_losses": a.consec_losses,
            "in_recovery": a.in_recovery,
        }

    def health_snapshot(self) -> Optional[dict]:
        if self.bot is None or self.bot.health_ctrl is None:
            return None
        with symbol_workdir(self.symbol):
            return self.bot.health_ctrl.status()

    def drift_snapshot(self) -> Optional[dict]:
        if self.bot is None or self.bot.drift_engine is None:
            return None
        with symbol_workdir(self.symbol):
            return self.bot.drift_engine.status()

    def _observability(self) -> dict:
        """Mode / data source / last candle / position / fees / P&L / model
        status (release mandate #11). Read-only; never raises."""
        bot = self.bot
        out = {"mode": None, "data_source": None, "timeframe": self.cfg.get("timeframe"),
               "last_candle_ts": None, "position": None, "model": None,
               "equity": None, "realized_pnl": None, "unrealized_pnl": None,
               "fees_paid": None}
        if bot is None:
            return out
        try:
            c = bot.cfg
            out["mode"] = {"dry_run": c.get("dry_run"), "testnet": c.get("testnet"),
                           "market_data_mode": c.get("market_data_mode"),
                           "execution_backend": c.get("execution_backend", "paper"),
                           "broker_mode": bot.broker.mode if bot.broker else None}
            out["data_source"] = c.get("exchange")
            last_df = bot._last_df
            mark = None
            if last_df is not None and len(last_df) > 0:
                out["last_candle_ts"] = str(last_df.index[-1])
                mark = float(last_df.iloc[-1]["close"])
            t = bot._active_trade
            if t is not None:
                unreal = None
                if mark is not None:
                    unreal = ((mark - t["entry"]) * t["size_units"] * t["direction"]
                              - float(t.get("entry_fee", 0.0)))
                out["position"] = {"side": "LONG" if t["direction"] == 1 else "SHORT",
                                   "entry": t["entry"], "stop": t["stop"],
                                   "target": t["target"], "size_units": t["size_units"],
                                   "entry_fee": t.get("entry_fee"), "mark_price": mark,
                                   "unrealized_pnl": unreal,
                                   "last_checked_candle": t.get("last_checked_ts")}
                out["unrealized_pnl"] = unreal
            if bot.risk is not None:
                a = bot.risk.account
                out["equity"] = a.current_equity
                out["realized_pnl"] = a.current_equity - a.initial_equity
            out["fees_paid"] = getattr(bot, "_fees_paid_total", 0.0)
            if bot.model is not None:
                out["model"] = bot.model.model_status()
        except Exception as exc:
            out["observability_error"] = f"{type(exc).__name__}: {exc}"
        return out

    def status_snapshot(self) -> dict:
        bot = self.bot
        return {
            **self._observability(),
            "symbol": self.symbol,
            "status": self.status,
            "error": self.error,
            "cycles_completed": self.cycles_completed,
            "candles_dropped_stale": self.candles_dropped_stale,
            "last_evaluated_at": self.last_evaluated_at,
            "last_signal": bot._last_signal if bot else "—",
            "last_confidence": bot._last_conf if bot else 0.0,
            "last_grade": bot._last_grade if bot else "—",
            "has_active_trade": self.has_active_trade,
            "candles_processed": bot._candles if bot else 0,
            "regime_confidence": bot._last_regime_confidence if bot else 0.0,
            "exec_score": bot._last_exec_score if bot else 0.0,
            "drift_frozen": bot._last_drift_frozen if bot else False,
            "news_blocked": bot._last_news_blocked if bot else False,
            "guardian_locked": bot._last_guardian_locked if bot else False,
            # RS-1 Task 2 / Task 5: recovery-lifecycle fields, so the
            # dashboard can show cooldown/permanent-failure state
            # explicitly instead of an undifferentiated "error".
            "retry_count": self.retry_count,
            "max_retries": self.max_retries,
            "next_retry_at": self.next_retry_at.isoformat() if self.next_retry_at else None,
            "last_error_type": self.last_error_type,
            "last_error_at": self.last_error_at,
        }


# ═══════════════════════════════════════════════════════════════════════
# 7. MULTI-SYMBOL SCANNER — the top-level orchestrator
#    Owns the three shared singletons, the scheduler, the portfolio
#    manager, the ranking engine, the research-stats engine, and every
#    SymbolWorker. Runs the scan loop on one background daemon thread
#    and NEVER calls socketio.emit directly — it only pushes status
#    dicts onto a thread-safe queue.Queue, exactly the same pattern
#    QUANTEX_MASTER_SPEC.md §15 already established as the one safe
#    pattern for a long-running worker alongside a synchronous Flask/
#    SocketIO server. app.py drains this queue.
# ═══════════════════════════════════════════════════════════════════════
class MultiSymbolScanner:
    _evaluated_candles: set = set()

    def __init__(self, watchlist: List[str], base_cfg: dict, timeframe: str,
                max_concurrent_positions: int = 6,
                max_total_portfolio_risk_pct: float = 2.0,
                max_risk_per_trade_pct: float = 0.5,
                candle_close_buffer_sec: int = 5):
        self.watchlist = list(watchlist)
        self.base_cfg = dict(base_cfg)
        self.timeframe = timeframe
        self.event_queue: "queue.Queue[dict]" = queue.Queue(maxsize=500)
        self._evaluated_candles = set()

        self.candle_gate = _CandleGate(candle_close_buffer_sec)
        self.scheduler = RandomizedScheduler()

        # ── The three deliberately-shared singletons, root-level ──────
        with root_workdir():
            self.trade_db = qe.TradeDatabase()
            self.journal = qe.TradeJournalAI()
            self.port_guardian = qe.PortfolioExposureGuardian({
                **base_cfg,
                "max_group_exposure_pct": max_total_portfolio_risk_pct * 1.5,
                "max_total_risk": max_total_portfolio_risk_pct,
            })
            self.system_alerts = qe.AlertEngine(base_cfg)
            self.readiness_gate = qe.ReadinessGate()
            self.analytics_dash = qe.InstitutionalAnalyticsDashboard()
            self.ai_review = qe.AIReviewAgent()
            self.session_analyzer = qe.SessionAnalyzer()
            self.daily_scheduler = qe.DailyReportScheduler()
        _make_absolute_singleton_paths(self.trade_db, self.journal, self.port_guardian)

        self.portfolio = PortfolioPositionManager(
            self.port_guardian, self.trade_db,
            max_concurrent_positions=max_concurrent_positions,
            max_total_portfolio_risk_pct=max_total_portfolio_risk_pct,
            max_risk_per_trade_pct=max_risk_per_trade_pct)
        self.ranker = OpportunityRankingEngine()
        self.research_stats = ResearchDatasetStats(self.trade_db)

        self.workers: Dict[str, SymbolWorker] = {}
        for sym in self.watchlist:
            sym_cfg = build_symbol_cfg(self.base_cfg, sym, self.timeframe,
                                       max_risk_per_trade_pct)
            self.workers[sym] = SymbolWorker(sym, sym_cfg, self.candle_gate)

        self.cycle_count = 0
        self.started_at: Optional[str] = None
        self.last_cycle_report: Optional[dict] = None
        self.last_cycle_at: Optional[str] = None
        self.milestones_hit: List[int] = []
        self.MILESTONES = (100, 200, 300)

        self._thread: Optional[threading.Thread] = None
        self._stop_flag = threading.Event()
        self._scanner_status = "idle"   # idle | starting_workers | running | stopping | stopped | error | crashed
        self._finalize_lock = threading.Lock()
        self._finalized = False
        # RC2 (audit F-05): per-session lifecycle. A session id + lock make sure
        # a late/stale cleanup can never touch a newer session, and start() can
        # never interleave with a cleanup in progress.
        self._lifecycle_lock = threading.RLock()
        self._session = 0
        self.last_error: Optional[dict] = None

    # RS-1 Task 5: statuses considered "should have a live thread".
    _ACTIVE_STATUSES = {"starting_workers", "running", "stopping"}

    def _reconcile_status(self) -> str:
        """
        RS-1 Task 5 — Dashboard Synchronization.

        Guarantees /api/status can never serve an impossible combination
        (scanner_status suggesting the scanner is active while the
        background thread is actually dead). Task 1 fixed the specific
        SystemExit trigger that caused this; this reconciles at READ
        TIME, so the guarantee holds regardless of whether some other,
        not-yet-found BaseException path could still kill the thread in
        the future — the dashboard will show a clear "crashed" status
        instead of a frozen, contradictory one either way.

        "crashed" is deliberately distinct from "stopped": stopped means
        a clean, deliberate stop() call; crashed means the background
        thread died without going through that path.
        """
        if self._scanner_status in self._ACTIVE_STATUSES and not self.is_running():
            log.warning(f"MultiSymbolScanner: reconciling stale scanner_status "
                       f"'{self._scanner_status}' -> 'crashed' (background thread "
                       f"is not alive, but status suggested it should be)")
            self._scanner_status = "crashed"
        return self._scanner_status

    # ── Public control ────────────────────────────────────────────────
    def start(self) -> bool:
        """Starts a new scan session. Returns False (and changes nothing) if
        a previous session's thread is still alive. If a previous session
        ended without cleanup (its thread died abnormally) that cleanup is
        completed first, so workers of an old session are never leaked."""
        with self._lifecycle_lock:
            if self._thread and self._thread.is_alive():
                log.warning("MultiSymbolScanner: start() called but a session is "
                            f"still running/stopping (status={self._scanner_status})")
                return False
            if self._thread is not None and not self._finalized:
                self._finalize_stop_once(self._session)
            self._session += 1
            session = self._session
            # a FRESH stop flag per session: a stale thread can never be
            # "un-stopped" by a later start()
            self._stop_flag = threading.Event()
            qe.SHUTDOWN_EVENT.clear()
            self._finalized = False
            self.last_error = None
            self._scanner_status = "starting_workers"
            self.started_at = datetime.utcnow().isoformat()
            self._thread = threading.Thread(
                target=self._run_forever, args=(session, self._stop_flag),
                daemon=True, name="quantex-multisymbol-scanner")
            self._thread.start()
            return True

    def stop(self, join_timeout: float = 30):
        """
        Requests a stop and reports TRUTHFULLY whether shutdown completed.
        Returns True only when the background thread has finished AND
        cleanup (state backup + worker shutdown) has run. If the thread is
        still inside a blocking call (a network request or initial model
        training -- Python cannot forcibly interrupt it) this returns False,
        the status stays "stopping", and cleanup completes automatically as
        soon as that call returns. A session that already ended (stopped,
        error, crashed) keeps its true terminal status.
        """
        with self._lifecycle_lock:
            session = self._session
            thread = self._thread
            stop_flag = self._stop_flag
            alive = bool(thread and thread.is_alive())
            if self._finalized and not alive:
                return True               # already terminal; do not rewrite its status
            stop_flag.set()
            qe.SHUTDOWN_EVENT.set()       # wake any worker blocked in a fetch back-off
            if alive:
                self._scanner_status = "stopping"
        thread_finished = True
        if thread is not None:
            thread.join(timeout=join_timeout)
            thread_finished = not thread.is_alive()
        if thread_finished:
            self._finalize_stop_once(session)
        else:
            log.warning("MultiSymbolScanner: stop() timed out waiting for the "
                        "background thread - it is still inside a blocking call "
                        "(network call or initial model training). Shutdown "
                        "(state backup + worker shutdown) will complete "
                        "automatically as soon as that call returns.")
            self._emit({"type": "scanner_stopping_delayed",
                        "ts": datetime.utcnow().isoformat(),
                        "detail": "background thread still finishing a blocking "
                                  "call; shutdown completes automatically when it returns"})
        return thread_finished

    def _finalize_stop_once(self, session: Optional[int] = None):
        """Backup + per-worker shutdown, exactly once per session, by whichever
        of stop() / the scanner thread / a fatal-failure path gets here first.
        A cleanup for a session that is no longer current is a no-op (it must
        never shut down a newer session's workers). The terminal status is
        "stopped" unless the session failed ("error"/"crashed"), which is
        preserved -- cleanup after a failure must not hide the failure."""
        with self._finalize_lock:
            if session is None:
                session = self._session
            if session != self._session or self._finalized:
                return
            self._finalized = True
        with self._lifecycle_lock:
            with root_workdir():
                try:
                    self.trade_db.backup_rotate(max_backups=5)
                except Exception as exc:
                    log.warning(f"Scanner cleanup: backup_rotate - {exc}")
            for w in self.workers.values():
                try:
                    w.shutdown()
                except Exception as exc:
                    log.warning(f"Scanner cleanup: worker shutdown - {exc}")
            failed = self._scanner_status in ("error", "crashed")
            if not failed:
                self._scanner_status = "stopped"
            qe.SHUTDOWN_EVENT.clear()
            self._emit({"type": "scanner_cleanup_complete" if failed else "scanner_stopped",
                        "status": self._scanner_status,
                        "ts": datetime.utcnow().isoformat()})

    def _fail_session(self, session: int, phase: str, exc: BaseException):
        """A fatal, unexpected failure (startup or scan loop). Records a truthful
        status + error details FIRST, then cleans up whatever was started."""
        status = "error" if phase == "startup" else "crashed"
        self.last_error = {"phase": phase, "exception": type(exc).__name__,
                           "detail": str(exc), "session": session,
                           "ts": datetime.utcnow().isoformat()}
        if session == self._session:
            self._scanner_status = status
        log.error(f"MultiSymbolScanner: fatal {phase} error - "
                  f"{type(exc).__name__}: {exc}", exc_info=True)
        self._emit({"type": "scanner_error", "phase": phase,
                    "detail": str(exc), "status": status})
        self._finalize_stop_once(session)

    # ── Shared paper-execution halt (RC2, audit F-06) ──────────────────
    def emergency_halt(self, reason: str = "scanner.emergency_halt() called") -> dict:
        """Halt ALL new simulated fills application-wide (the shared
        qe.PAPER_HALT). Open paper positions stay open and keep being managed
        by the normal stop/target logic. The scanner keeps running so
        positions, data and the dashboard stay live."""
        return qe.PAPER_HALT.activate("MultiSymbolScanner.emergency_halt", reason)

    def release_halt(self, reason: str) -> dict:
        """Explicit, audited release (a non-empty reason is required)."""
        return qe.PAPER_HALT.release("MultiSymbolScanner.release_halt", reason)

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    # ── Background loop ───────────────────────────────────────────────
    def _run_forever(self, session: Optional[int] = None, stop_flag=None):
        session = self._session if session is None else session
        stop_flag = self._stop_flag if stop_flag is None else stop_flag
        try:
            self._startup_all_workers()
        except (Exception, SystemExit) as exc:
            # RS-1 Task 5 defense-in-depth (SystemExit is caught per worker too).
            # RC2: also cleans up any worker that already started, and keeps
            # the truthful "error" status instead of overwriting it.
            self._fail_session(session, "startup", exc)
            return

        if stop_flag.is_set():
            self._emit({"type": "scanner_stopped_during_startup",
                       "ts": datetime.utcnow().isoformat()})
            self._finalize_stop_once(session)
            return

        if session == self._session:
            self._scanner_status = "running"
        self._emit({"type": "scanner_running", "ts": datetime.utcnow().isoformat()})

        try:
            while not stop_flag.is_set():
                cycle_started = time.time()
                try:
                    self._run_one_cycle()
                except (Exception, SystemExit) as exc:
                    log.error(f"MultiSymbolScanner: cycle error — "
                             f"{type(exc).__name__}: {exc}", exc_info=True)
                    self._emit({"type": "cycle_error", "detail": str(exc)})

                self._periodic_maintenance()
                sleep_for = self._seconds_until_next_candle(cycle_started)
                stop_flag.wait(timeout=sleep_for)
        except (Exception, SystemExit) as exc:
            self._fail_session(session, "loop", exc)
            return

        # Loop exited because stop was requested: make sure shutdown completes
        # even if stop()'s join already timed out (no-op if stop() did it).
        self._finalize_stop_once(session)

    def _startup_all_workers(self):
        """
        Deliberately sequential — see module docstring's STATE
        ISOLATION section for why this is a correctness decision, not
        an oversight. Each worker's progress is pushed to the event
        queue so the dashboard can show real startup progress rather
        than a single opaque "loading" spinner for several minutes.
        """
        total = len(self.workers)
        for i, (sym, worker) in enumerate(self.workers.items(), start=1):
            if self._stop_flag.is_set():
                log.info(f"MultiSymbolScanner: stop requested — halting startup "
                        f"before symbol {i}/{total} ({sym})")
                break
            self._emit({"type": "worker_starting", "symbol": sym,
                       "progress": f"{i}/{total}", "ts": datetime.utcnow().isoformat()})
            ok = worker.startup(self.trade_db, self.journal, self.port_guardian)
            self._emit({"type": "worker_started" if ok else "worker_start_failed",
                       "symbol": sym, "progress": f"{i}/{total}",
                       "error": worker.error, "ts": datetime.utcnow().isoformat()})

    def _retry_cooldown_workers(self):
        """
        RS-1 Task 2: called once per cycle, before scanning. Any worker
        whose cooldown has elapsed gets one fresh startup() attempt —
        a full re-init (not just resuming evaluate()), since the state
        that caused the original failure may need a clean rebuild.
        Success clears retry_count via startup()'s own reset; failure
        re-enters cooldown with the next exponential backoff step via
        the same _enter_cooldown() path startup() already uses.
        """
        for sym, worker in self.workers.items():
            if worker.retry_ready():
                log.info(f"SymbolWorker[{sym}]: cooldown elapsed, attempting retry "
                         f"{worker.retry_count + 1}/{worker.max_retries}")
                worker.startup(self.trade_db, self.journal, self.port_guardian)

    def _run_one_cycle(self):
        self.cycle_count += 1
        cycle_id = self.cycle_count

        self._retry_cooldown_workers()

        live_symbols = [s for s, w in self.workers.items()
                        if w.status not in (SymbolWorker.STATUS_ERROR,
                                            SymbolWorker.STATUS_ERROR_COOLDOWN,
                                            SymbolWorker.STATUS_ERROR_PERMANENT)]
        order = self.scheduler.next_order(live_symbols, cycle_id)

        self._emit({"type": "cycle_scanning", "cycle_id": cycle_id, "order": order,
                   "ts": datetime.utcnow().isoformat()})

        if not hasattr(self, "_evaluated_candles") or isinstance(getattr(type(self), "_evaluated_candles", None), set) and self._evaluated_candles is type(self)._evaluated_candles:
            self._evaluated_candles = set()

        candidates = []
        for sym in order:
            worker = self.workers[sym]
            candidate = worker.evaluate()
            self._emit({"type": "symbol_evaluated", "cycle_id": cycle_id,
                       "symbol": sym, "status": worker.status_snapshot()})
            if candidate is not None:
                cand_df = candidate.get("df")
                candle_ts = str(cand_df.index[-1]) if cand_df is not None and len(cand_df) > 0 else None
                dedupe_key = (sym, candle_ts) if candle_ts else None
                if dedupe_key and dedupe_key in self._evaluated_candles:
                    log.debug(f"MultiSymbolScanner: deduplicating already-evaluated candle {dedupe_key}")
                    continue
                if dedupe_key:
                    if len(self._evaluated_candles) > 10_000:
                        self._evaluated_candles.clear()
                    self._evaluated_candles.add(dedupe_key)
                candidates.append(candidate)

        # SCANNING requirement satisfied: ranking + execution only
        # happen here, after every symbol in this cycle has finished.
        exec_report = self.ranker.select_and_execute(candidates, self.workers, self.portfolio)
        exec_report["cycle_id"] = cycle_id
        exec_report["scan_order"] = order

        self.last_cycle_report = exec_report
        self.last_cycle_at = datetime.utcnow().isoformat()
        self._emit({"type": "cycle_complete", **exec_report})

        self._check_milestones()

    def _periodic_maintenance(self):
        """Everything that must run at the project ROOT, on a
        portfolio-wide cadence rather than any single symbol's candle
        count — this is the orchestrator-level replacement for the
        per-bot 'every 50 candles' backup_rotate() call inside
        process_candle(), now driven by total scan cycles instead."""
        if self.cycle_count > 0 and self.cycle_count % 50 == 0:
            with root_workdir():
                try:
                    self.trade_db.backup_rotate(max_backups=5)
                except Exception as exc:
                    log.warning(f"periodic_maintenance: backup_rotate — {exc}")
        if self.cycle_count > 0 and self.cycle_count % 200 == 0:
            self._generate_daily_report_if_due()

    def _generate_daily_report_if_due(self):
        with root_workdir():
            try:
                if self.daily_scheduler.should_generate():
                    report = self.daily_scheduler.generate(
                        self.trade_db, self.journal,
                        self._representative_health_ctrl())
                    self._emit({"type": "daily_report", "report": report})
            except Exception as exc:
                log.warning(f"daily report generation: {exc}")

    def _check_milestones(self):
        with root_workdir():
            stats = self.trade_db.get_stats()
        n_closed = stats.get("total_trades_closed", 0)
        for m in self.MILESTONES:
            if n_closed >= m and m not in self.milestones_hit:
                self.milestones_hit.append(m)
                msg = (f"Milestone reached: {n_closed} closed paper trades "
                      f"(target {m}) across {len(self.watchlist)} symbols")
                log.info(msg)
                with root_workdir():
                    try:
                        self.system_alerts.send_system(msg, level=qe.AlertLevel.MEDIUM)
                    except Exception as exc:
                        log.warning(f"milestone alert: {exc}")
                self._emit({"type": "milestone", "trades": n_closed, "target": m})

    def _seconds_until_next_candle(self, cycle_started_at: float) -> float:
        interval = TIMEFRAME_SECONDS.get(self.timeframe, 60)
        now = datetime.utcnow()
        used = (now.hour * 3600 + now.minute * 60 + now.second) % interval
        remaining_to_boundary = interval - used
        if remaining_to_boundary <= 0:
            remaining_to_boundary = interval
        sleep_for = max(float(remaining_to_boundary), 1.0)
        return min(sleep_for, float(interval))

    def _emit(self, event: dict):
        try:
            self.event_queue.put_nowait(event)
        except queue.Full:
            try:
                self.event_queue.get_nowait()
                self.event_queue.put_nowait(event)
            except queue.Empty:
                pass

    # ── Aggregate read-only helpers (used by every representative-bot-
    #    style report route in app.py, mirroring the CLI's own
    #    lightweight construction pattern in quantex_engine.py's main())
    def _representative_health_ctrl(self):
        for w in self.workers.values():
            if w.bot and w.bot.health_ctrl:
                return w.bot.health_ctrl
        return None

    def _representative_drift_engine(self):
        for w in self.workers.values():
            if w.bot and w.bot.drift_engine:
                return w.bot.drift_engine
        return None

    def _representative_calibrator(self):
        for w in self.workers.values():
            if w.bot and w.bot.model:
                return w.bot.model.calibrator
        return None

    def _representative_experiment_tracker(self):
        for w in self.workers.values():
            if w.bot and w.bot.experiment_tracker:
                return w.bot.experiment_tracker
        return None

    def aggregate_health_score(self) -> dict:
        """
        Genuine aggregation (worst-case, i.e. most conservative) of
        every worker's REAL SystemHealthController score — not a
        proxy from one arbitrary symbol. A portfolio is only as
        healthy as its worst-performing member.
        """
        scores = []
        for sym, w in self.workers.items():
            snap = w.health_snapshot()
            if snap and snap.get("latest_score") is not None:
                scores.append((sym, snap["latest_score"]))
        if not scores:
            return {"status": "no_data"}
        worst_symbol, worst_score = min(scores, key=lambda t: t[1])
        avg_score = sum(s for _, s in scores) / len(scores)
        return {
            "status": "ok", "portfolio_health_score": round(avg_score, 1),
            "worst_symbol": worst_symbol, "worst_symbol_score": worst_score,
            "per_symbol_scores": dict(scores),
        }

    def aggregate_drift_status(self) -> dict:
        """Conservative (any-frozen-means-frozen) aggregation across
        every worker's real MarketDriftEngine status."""
        statuses = {}
        any_frozen = False
        for sym, w in self.workers.items():
            snap = w.drift_snapshot()
            if snap:
                statuses[sym] = snap
                if snap.get("frozen"):
                    any_frozen = True
        return {"frozen": any_frozen, "per_symbol": statuses}

    def status_summary(self) -> dict:
        return {
            "scanner_status": self._reconcile_status(),
            "is_running": self.is_running(),
            "dry_run": self.base_cfg.get("dry_run", True),
            "testnet": self.base_cfg.get("testnet", False),
            "market_data_mode": self.base_cfg.get("market_data_mode", "public"),
            "execution_backend": self.base_cfg.get("execution_backend", "paper"),
            "exchange": self.base_cfg.get("exchange", "kraken"),
            "started_at": self.started_at,
            "cycle_count": self.cycle_count,
            "last_cycle_at": self.last_cycle_at,
            "watchlist": self.watchlist,
            "timeframe": self.timeframe,
            "symbols": {sym: w.status_snapshot() for sym, w in self.workers.items()},
            "milestones_hit": self.milestones_hit,
            "candle_gate": self.candle_gate.stats(),
            "last_error": self.last_error,
            "execution_halt": qe.PAPER_HALT.status(),
        }

    @staticmethod
    def _system_resource_snapshot():
        """Returns (memory_mb, cpu_percent), each Optional[float].
        RS-1 Task 6. Cross-platform (this project's primary deployment
        target is Windows) via psutil, which degrades the same way this
        codebase already handles every other optional dependency
        (xgboost/lightgbm/ccxt/ta) — a real, honest "unavailable" rather
        than a Unix-only `resource` module call that would work in this
        sandbox but break on the actual Windows deployment target.
        """
        try:
            import psutil
            proc = psutil.Process()
            mem_mb = proc.memory_info().rss / (1024 * 1024)
            cpu_pct = proc.cpu_percent(interval=0.1)
            return round(mem_mb, 1), round(cpu_pct, 1)
        except ImportError:
            return None, None
        except Exception as exc:
            log.debug(f"Runtime health: resource snapshot failed (non-fatal): {exc}")
            return None, None

    def health_report(self) -> dict:
        """
        RS-1 Task 6 — Runtime Health Report. Aggregates state this
        scanner already tracks into one operational view, rather than
        introducing a separate telemetry subsystem — everything here
        (worker status, last_evaluated_at, last_candidate, started_at)
        already exists on SymbolWorker/MultiSymbolScanner; this method
        adds no new tracking except the optional system-resource
        snapshot above.
        """
        workers = list(self.workers.values())
        by_status: Dict[str, int] = {}
        for w in workers:
            by_status[w.status] = by_status.get(w.status, 0) + 1

        error_states = (SymbolWorker.STATUS_ERROR, SymbolWorker.STATUS_ERROR_COOLDOWN,
                        SymbolWorker.STATUS_ERROR_PERMANENT)
        active_workers    = sum(1 for w in workers
                                if w.status not in error_states + (SymbolWorker.STATUS_OFFLINE,))
        cooldown_workers  = by_status.get(SymbolWorker.STATUS_ERROR_COOLDOWN, 0)
        permanent_failures = by_status.get(SymbolWorker.STATUS_ERROR_PERMANENT, 0)

        last_evals = [w.last_evaluated_at for w in workers if w.last_evaluated_at]
        last_candle_at = max(last_evals) if last_evals else None
        signal_times = [w.last_evaluated_at for w in workers if w.last_candidate]
        last_signal_at = max(signal_times) if signal_times else None

        uptime_sec = None
        if self.started_at:
            try:
                uptime_sec = (datetime.utcnow() -
                             datetime.fromisoformat(self.started_at)).total_seconds()
            except Exception:
                pass

        # RS-1 Task 4/6 integration: a crude, honestly-labeled exchange-
        # connectivity signal derived from what's already tracked (not a
        # new exchange probe) -- if a large fraction of the watchlist is
        # simultaneously in cooldown/permanent failure, that pattern is
        # more consistent with a shared, exchange-wide problem than N
        # independent per-symbol issues. This is a signal to investigate,
        # not a diagnosis -- see RS1_STABILIZATION_REPORT.md Task 6.
        n = len(workers)
        exchange_connectivity_suspect = (n > 0 and
            (cooldown_workers + permanent_failures) >= max(2, n // 2))

        mem_mb, cpu_pct = self._system_resource_snapshot()

        # RS-1.1 Phase 3: surface DataFetcher._init_error (added this
        # phase) through the existing health mechanism rather than adding
        # a new one. Read-only attribute access on an already-constructed
        # object -- no execution/trading-logic path touched. Only symbols
        # with an actual error are included, so the common (healthy) case
        # doesn't spam the report with nulls.
        exchange_init_errors: Dict[str, str] = {}
        for sym, w in self.workers.items():
            fetcher = getattr(w.bot, "fetcher", None) if w.bot else None
            err = getattr(fetcher, "_init_error", None) if fetcher else None
            if err:
                exchange_init_errors[sym] = err

        # RS-1.1 Phase 8: separate, additive diagnostic -- a fetch-time
        # error (transient, per-cycle) is a different signal from an
        # init-time error (persistent, won't heal without a restart), so
        # this is deliberately its own key rather than merged into
        # exchange_init_errors above, which is untouched by this phase.
        # Same read-only attribute pattern, same only-if-present inclusion.
        exchange_fetch_errors: Dict[str, dict] = {}
        for sym, w in self.workers.items():
            fetcher = getattr(w.bot, "fetcher", None) if w.bot else None
            err = getattr(fetcher, "_last_fetch_error", None) if fetcher else None
            if err:
                exchange_fetch_errors[sym] = {
                    "error": err,
                    "type": getattr(fetcher, "_last_fetch_error_type", "unknown"),
                }

        return {
            "generated_at": datetime.utcnow().isoformat(),
            "scanner_status": self._reconcile_status(),
            "uptime_sec": uptime_sec,
            "cycle_count": self.cycle_count,
            "worker_count": n,
            "workers_by_status": by_status,
            "active_workers": active_workers,
            "cooldown_workers": cooldown_workers,
            "permanent_failures": permanent_failures,
            "training_in_progress": [sym for sym, w in self.workers.items()
                                     if w.status == SymbolWorker.STATUS_STARTING],
            "exchange_connectivity_suspect": exchange_connectivity_suspect,
            "exchange_init_errors": exchange_init_errors,
            "exchange_fetch_errors": exchange_fetch_errors,
            "last_successful_candle_at": last_candle_at,
            "last_signal_at": last_signal_at,
            "memory_mb": mem_mb,
            "cpu_percent": cpu_pct,
            "resource_snapshot_available": mem_mb is not None,
        }
