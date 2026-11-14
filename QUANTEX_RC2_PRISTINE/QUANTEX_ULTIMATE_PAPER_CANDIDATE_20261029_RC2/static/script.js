// ═══════════════════════════════════════════════════════════════════
// QUANTEX Stage F1 — Dashboard behaviour layer
// Every number rendered here comes straight from a REST call to this
// project's own app.py, or a live event relayed from
// MultiSymbolScanner.event_queue over the scanner_event socket. Never
// simulated client-side.
// ═══════════════════════════════════════════════════════════════════

const state = {
  activeView: "overview",
  watchlistSelection: new Set(),
  signalsRejectedOnly: false,
  lastStatus: null,
};

// ── Toasts ────────────────────────────────────────────────────────
function toast(msg, kind = "") {
  const stack = document.getElementById("toasts");
  const el = document.createElement("div");
  el.className = `toast ${kind}`.trim();
  el.textContent = msg;
  stack.appendChild(el);
  setTimeout(() => el.remove(), 6000);
}

// ── Fetch helper ─────────────────────────────────────────────────
async function api(path, opts) {
  try {
    const res = await fetch(path, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      toast(data.error || `${path} failed (${res.status})`, "err");
      return null;
    }
    return data;
  } catch (e) {
    toast(`Network error calling ${path}`, "err");
    return null;
  }
}

// ── Navigation ────────────────────────────────────────────────────
function initNav() {
  document.querySelectorAll(".nav-item").forEach(item => {
    item.addEventListener("click", () => switchView(item.dataset.view));
  });
}

const VIEW_LOADERS = {
  overview: loadOverview,
  portfolio: loadPortfolio,
  research: loadResearch,
  trades: loadTrades,
  signals: loadSignals,
  candidates: loadCandidates,
  analytics: loadAnalytics,
  readiness: loadReadiness,
  health: loadHealth,
  errors: loadErrors,
};

function switchView(view) {
  state.activeView = view;
  document.querySelectorAll(".nav-item").forEach(n => n.classList.toggle("active", n.dataset.view === view));
  document.querySelectorAll(".view").forEach(v => v.classList.toggle("active", v.dataset.view === view));
  if (VIEW_LOADERS[view]) VIEW_LOADERS[view]();
}

// ── Formatting helpers ───────────────────────────────────────────
function fmtNum(x, digits = 2) {
  if (x === null || x === undefined || Number.isNaN(x)) return "—";
  return Number(x).toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits });
}
function fmtPct(x, digits = 2) {
  if (x === null || x === undefined || Number.isNaN(x)) return "—";
  return `${fmtNum(x, digits)}%`;
}
function fmtUsd(x) {
  if (x === null || x === undefined || Number.isNaN(x)) return "—";
  return `$${fmtNum(x, 2)}`;
}
function fmtTime(iso) {
  if (!iso) return "—";
  try {
    const d = new Date(iso.endsWith("Z") ? iso : iso + "Z");
    return d.toLocaleString(undefined, { month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" });
  } catch (e) { return iso; }
}
function pnlClass(x) { return x > 0 ? "num-up" : x < 0 ? "num-down" : ""; }
function esc(s) { const d = document.createElement("div"); d.textContent = s ?? ""; return d.innerHTML; }

// ═══════════════════════════════════════════════════════════════════
// TOP BAR + STATUS POLLING
// ═══════════════════════════════════════════════════════════════════
async function refreshStatus() {
  const data = await api("/api/status");
  if (!data) return;
  state.lastStatus = data;
  renderTopbar(data);
  renderHeatmap(data);
  if (state.activeView === "overview") renderOverviewKpis(data);
  renderStartupProgress(data);
}

function renderTopbar(data) {
  const pill = document.getElementById("tbPill");
  const pillText = document.getElementById("tbPillText");
  const status = data.scanner_status || "not_started";
  // RS-1 Task 5: "crashed" gets its own explicit error-styled state,
  // matching what "error" already gets -- previously any status other
  // than running/error/stopping fell through to the generic "idle"
  // look, which is exactly the kind of misleading combination (a
  // dead scanner rendered as a calm gray "idle" pill) this task exists
  // to eliminate.
  pill.className = "pill " + (
    status === "running" ? "running" :
    status === "error" || status === "crashed" ? "error" :
    status === "stopping" ? "stopping" : "idle");
  pillText.textContent = status.replace(/_/g, " ") + (status === "crashed" ? " (unexpected stop)" : "");

  document.getElementById("tbScanner").textContent = status.replace(/_/g, " ");
  document.getElementById("tbWatchlist").textContent = data.watchlist ? `${data.watchlist.length} symbols` : "—";
  document.getElementById("tbTimeframe").textContent = data.timeframe || "—";
  document.getElementById("tbCycle").textContent = data.cycle_count ?? "—";

  document.getElementById("startBtn").disabled = data.is_running === true;
  document.getElementById("stopBtn").disabled = data.is_running !== true;
}

async function refreshModeBanner() {
  const cfg = await api("/api/config");
  if (!cfg) return;
  const execution = cfg.dry_run === true || cfg.execution_backend === "paper"
    ? "PAPER"
    : "LIVE";
  const market = String(cfg.market_data_mode || (cfg.testnet ? "testnet" : "public")).toUpperCase();
  const executionLabel = execution === "PAPER" ? "SIMULATED" : "EXCHANGE";
  const exchange = cfg.exchange ? ` · ${String(cfg.exchange).toUpperCase()}` : "";
  const banner = document.getElementById("modeBannerText");
  if (banner) {
    banner.textContent = `MODE: ${execution} · MARKET DATA: ${market}${exchange} · EXECUTION: ${executionLabel}`;
  }
}

function renderHeatmap(data) {
  const el = document.getElementById("heatmap");
  const meta = document.getElementById("heatmapMeta");
  if (!data.symbols || Object.keys(data.symbols).length === 0) {
    el.innerHTML = '<div class="empty-state">Scanner not started — go to Control to begin.</div>';
    meta.textContent = "";
    return;
  }
  meta.textContent = `${Object.keys(data.symbols).length} symbols · gate dropped ${data.candle_gate?.candles_dropped ?? 0} stale candles`;
  el.innerHTML = Object.values(data.symbols).map(s => `
    <div class="heat-tile" data-status="${s.status}">
      <div class="sym">${esc(s.symbol)}</div>
      <div class="st">${esc(s.status)}${s.has_active_trade ? " · open" : ""}</div>
      <div class="sig">${s.last_signal !== "—" ? `${esc(s.last_signal)} ${fmtNum(s.last_confidence,0)}%` : "—"}</div>
      ${renderTileDetail(s)}
    </div>
  `).join("");
}

// Per-symbol operational detail (release observability requirement): model
// lifecycle state, last closed candle, open paper position with stop/target
// and unrealized P&L, equity and fees. Every value comes straight from the
// worker snapshot; nothing is computed or defaulted here.
function renderTileDetail(s) {
  const parts = [];
  if (s.model) {
    const lp = s.model.last_predict_status;
    parts.push(`model: ${s.model.state}${lp && lp !== "ok" ? ` (${lp})` : ""}`);
    if (s.model.invalid_reason) parts.push(`model problem: ${s.model.invalid_reason}`);
  }
  if (s.last_candle_ts) parts.push(`candle ${String(s.last_candle_ts).slice(0, 19)}`);
  if (s.position) {
    const p = s.position;
    parts.push(`${p.side} @${fmtNum(p.entry, 2)} SL ${fmtNum(p.stop, 2)} TP ${fmtNum(p.target, 2)} · unrealized ${fmtNum(p.unrealized_pnl, 2)}`);
  }
  if (s.equity !== null && s.equity !== undefined) {
    parts.push(`equity ${fmtNum(s.equity, 2)} · realized ${fmtNum(s.realized_pnl, 2)} · fees ${fmtNum(s.fees_paid, 2)}`);
  }
  if (s.error) parts.push(`error: ${s.error}`);
  return parts.map(t => `<div class="det">${esc(t)}</div>`).join("");
}

function renderStartupProgress(data) {
  const el = document.getElementById("startupProgress");
  if (!data.symbols || Object.keys(data.symbols).length === 0) {
    el.innerHTML = '<div class="empty-state">Not started</div>';
    return;
  }
  const rows = Object.values(data.symbols).map(s => `
    <div style="display:flex;justify-content:space-between;padding:6px 0;border-bottom:1px solid var(--border);">
      <span class="mono">${esc(s.symbol)}</span>
      <span class="mono" style="color:${ERROR_STATUSES.has(s.status) ? 'var(--down)' : s.status === 'starting' ? 'var(--info)' : 'var(--up)'}">${esc(s.status)}${s.error ? " — " + esc(s.error) : ""}${s.status === 'error_cooldown' && s.next_retry_at ? ` (retry ${s.retry_count}/${s.max_retries})` : ''}</span>
    </div>`).join("");
  el.innerHTML = rows;
}

// RS-1 Task 5: shared helper so "is this worker in some error state"
// is defined once, not duplicated (and re-diverging) across the three
// places that need it.
const ERROR_STATUSES = new Set(["error", "error_cooldown", "error_permanent"]);

function renderOverviewKpis(data) {
  const symbols = Object.values(data.symbols || {});
  const online = symbols.filter(s => !ERROR_STATUSES.has(s.status) && s.status !== "offline").length;
  document.getElementById("kpiSymbolsOnline").textContent = `${online}/${symbols.length || 0}`;
  const errorCount = symbols.filter(s => ERROR_STATUSES.has(s.status)).length;
  document.getElementById("kpiSymbolsOnlineFoot").textContent = errorCount
    ? `${errorCount} in error/cooldown` : "all healthy";
  document.getElementById("kpiClosedTrades").textContent = document.getElementById("tbTrades").textContent;

  const gate = data.candle_gate || {};
  document.getElementById("overviewGate").innerHTML = `
    <div class="explain-grid">
      <div class="explain-item"><div class="k">Checks run</div><div class="v">${gate.checks_run ?? 0}</div></div>
      <div class="explain-item"><div class="k">Candles dropped</div><div class="v">${gate.candles_dropped ?? 0}</div></div>
      <div class="explain-item"><div class="k">Drop rate</div><div class="v">${fmtPct(gate.drop_rate_pct)}</div></div>
    </div>`;
}

async function loadOverview() {
  const [status, portfolio] = await Promise.all([api("/api/status"), api("/api/portfolio")]);
  if (status) { renderTopbar(status); renderHeatmap(status); renderOverviewKpis(status); renderStartupProgress(status); }
  if (portfolio && portfolio.exposure) {
    document.getElementById("kpiOpenPositions").textContent = `${(portfolio.open_trades||[]).length}`;
    document.getElementById("kpiOpenPositionsFoot").textContent = `${portfolio.exposure.concurrent_slots_available ?? "—"} slots free`;
  }
  if (portfolio && portfolio.account && portfolio.account.status === "ok") {
    document.getElementById("kpiDrawdown").textContent = fmtPct(portfolio.account.portfolio_drawdown_pct);
    document.getElementById("tbEquity").textContent = fmtUsd(portfolio.account.portfolio_current_equity);
    document.getElementById("kpiClosedTrades").textContent = portfolio.account.portfolio_total_trades ?? "—";
    document.getElementById("tbTrades").textContent = portfolio.account.portfolio_total_trades ?? "—";
  }
  const cand = await api("/api/candidates");
  renderOverviewCycle(cand);
}

function renderOverviewCycle(cand) {
  const el = document.getElementById("overviewCycle");
  if (!cand || cand.status === "no_cycle_completed_yet") {
    el.innerHTML = '<div class="empty-state">No cycle completed yet</div>';
    return;
  }
  const rows = (cand.ranked_order || []).map((c, i) => `
    <div style="display:flex;justify-content:space-between;padding:5px 0;border-bottom:1px solid var(--border);">
      <span class="mono">#${i+1} ${esc(c.symbol)}</span><span class="mono">${fmtNum(c.rank_score,1)}</span>
    </div>`).join("") || '<div class="muted">No tradeable candidates this cycle</div>';
  el.innerHTML = `
    <div class="muted" style="margin-bottom:8px;">Cycle #${cand.cycle_id} · ${cand.executed?.length||0} executed · ${cand.skipped?.length||0} skipped</div>
    ${rows}`;
}

// ═══════════════════════════════════════════════════════════════════
// PORTFOLIO
// ═══════════════════════════════════════════════════════════════════
async function loadPortfolio() {
  const data = await api("/api/portfolio");
  if (!data) return;
  const exp = data.exposure || {};
  const acct = data.account || {};

  document.getElementById("pfRiskUsed").textContent = fmtPct(exp.total_exposure);
  document.getElementById("pfRiskBudget").textContent = `of ${fmtPct(exp.max_total_portfolio_risk_pct)} budget · ${fmtPct(exp.remaining_total_risk_pct)} free`;
  document.getElementById("pfSlots").textContent = `${exp.concurrent_slots_available ?? "—"}`;
  document.getElementById("pfSlotsFoot").textContent = `of ${exp.max_concurrent_positions ?? "—"} max concurrent`;

  if (acct.status === "ok") {
    document.getElementById("pfDaily").textContent = fmtPct(acct.portfolio_daily_pnl_pct);
    document.getElementById("pfDaily").className = "kpi-value " + pnlClass(acct.portfolio_daily_pnl_pct).replace("num-", "");
    document.getElementById("pfWeekly").textContent = fmtPct(acct.portfolio_weekly_pnl_pct);
    document.getElementById("pfWeekly").className = "kpi-value " + pnlClass(acct.portfolio_weekly_pnl_pct).replace("num-", "");
  }

  const groups = exp.by_group || {};
  document.getElementById("pfGroups").innerHTML = Object.keys(groups).length
    ? Object.entries(groups).map(([g, v]) => `
        <div style="margin-bottom:10px;">
          <div style="display:flex;justify-content:space-between;font-size:12px;margin-bottom:4px;">
            <span class="mono">${esc(g)}</span><span class="mono">${fmtPct(v)}</span>
          </div>
          <div class="progress-bar"><div style="width:${Math.min(100, (v/(exp.max_group_exposure_pct||3))*100)}%"></div></div>
        </div>`).join("")
    : '<div class="empty-state">No exposure yet</div>';

  const openTbody = document.querySelector("#pfOpenTable tbody");
  const openTrades = data.open_trades || [];
  openTbody.innerHTML = openTrades.length ? openTrades.map(t => `
    <tr>
      <td>${esc(t.symbol)}</td>
      <td>${t.direction === 1 ? '<span class="tag buy">LONG</span>' : '<span class="tag sell">SHORT</span>'}</td>
      <td>${fmtNum(t.entry_price, 4)}</td>
      <td>${fmtTime(t.time_open)}</td>
      <td>${fmtPct(t.confidence, 0)}</td>
    </tr>`).join("") : '<tr><td colspan="5" class="empty-state">No open positions</td></tr>';
}

// ═══════════════════════════════════════════════════════════════════
// RESEARCH DATASET
// ═══════════════════════════════════════════════════════════════════
function renderCounts(el, counts) {
  const total = Object.values(counts || {}).reduce((a, b) => a + b, 0) || 1;
  el.innerHTML = Object.entries(counts || {}).map(([k, v]) => `
    <div style="margin-bottom:8px;">
      <div style="display:flex;justify-content:space-between;font-size:12px;margin-bottom:3px;">
        <span class="mono">${esc(k)}</span><span class="mono">${v}</span>
      </div>
      <div class="progress-bar"><div style="width:${(v/total)*100}%"></div></div>
    </div>`).join("") || '<div class="empty-state">No data yet</div>';
}

async function loadResearch() {
  const data = await api("/api/research-stats");
  if (!data) return;
  const ds = data.dataset || {};

  if (ds.status === "no_trades_yet") {
    document.getElementById("rsRemaining").textContent = ds.readiness_target ?? "300";
    document.getElementById("rsEta").textContent = "no trades closed yet";
  } else {
    document.getElementById("rsRemaining").textContent = ds.trades_remaining ?? "—";
    const eta = ds.eta_to_readiness_trade_count;
    document.getElementById("rsEta").textContent = eta ? `≈ ${eta.estimated_days_remaining}d · ready ~${eta.estimated_ready_date}` : "insufficient history for a projection yet";
    document.getElementById("rsRate").textContent = ds.trades_per_day != null ? fmtNum(ds.trades_per_day, 2) : "—";
    document.getElementById("rsHold").textContent = ds.average_holding_time_human || "—";

    document.getElementById("rsSymEnt").textContent = `entropy ${fmtNum(ds.symbol_diversity?.normalized_entropy, 2)}`;
    document.getElementById("rsSessEnt").textContent = `entropy ${fmtNum(ds.session_diversity?.normalized_entropy, 2)}`;
    document.getElementById("rsRegEnt").textContent = `entropy ${fmtNum(ds.regime_diversity?.normalized_entropy, 2)}`;
    renderCounts(document.getElementById("rsSymCounts"), ds.symbol_diversity?.counts);
    renderCounts(document.getElementById("rsSessCounts"), ds.session_diversity?.counts);
    renderCounts(document.getElementById("rsRegCounts"), ds.regime_diversity?.counts);
  }

  const fair = data.scan_order_fairness || {};
  const positions = fair.average_scan_position_by_symbol || {};
  document.getElementById("rsFairness").innerHTML = Object.keys(positions).length
    ? `<div class="muted" style="margin-bottom:8px;">${fair.cycles_recorded} cycles recorded</div>` +
      Object.entries(positions).map(([sym, avg]) => `
        <div style="display:flex;justify-content:space-between;padding:4px 0;border-bottom:1px solid var(--border);">
          <span class="mono">${esc(sym)}</span><span class="mono">avg position ${fmtNum(avg,2)}</span>
        </div>`).join("")
    : '<div class="empty-state">No cycles recorded yet</div>';
}

// ═══════════════════════════════════════════════════════════════════
// TRADES
// ═══════════════════════════════════════════════════════════════════
function populateSymbolFilter(selectEl) {
  if (selectEl.options.length > 1) return;
  const status = state.lastStatus;
  const symbols = status && status.symbols ? Object.keys(status.symbols) : [];
  symbols.forEach(s => {
    const o = document.createElement("option");
    o.value = s; o.textContent = s;
    selectEl.appendChild(o);
  });
}

async function loadTrades() {
  const sel = document.getElementById("tradesSymbolFilter");
  populateSymbolFilter(sel);
  const symbol = sel.value;
  const qs = new URLSearchParams({ limit: "500", closed_only: "false" });
  if (symbol) qs.set("symbol", symbol);
  const data = await api(`/api/trades?${qs.toString()}`);
  if (!data) return;
  document.getElementById("navTradesBadge").textContent = data.count;
  const tbody = document.querySelector("#tradesTable tbody");
  tbody.innerHTML = data.trades.length ? data.trades.map(t => `
    <tr>
      <td>${t.id}</td>
      <td>${esc(t.symbol)}</td>
      <td>${t.direction === 1 ? '<span class="tag buy">LONG</span>' : '<span class="tag sell">SHORT</span>'}</td>
      <td>${fmtTime(t.time_open)}</td>
      <td>${t.time_close ? fmtTime(t.time_close) : '<span class="muted">open</span>'}</td>
      <td>${fmtNum(t.entry_price, 4)}</td>
      <td>${t.exit_price ? fmtNum(t.exit_price, 4) : "—"}</td>
      <td class="${pnlClass(t.profit_loss_pct)}">${t.profit_loss_pct != null ? fmtPct(t.profit_loss_pct) : "—"}</td>
      <td>${t.result || "—"}</td>
      <td>${esc(t.regime || "—")}</td>
    </tr>`).join("") : '<tr><td colspan="10" class="empty-state">No trades yet</td></tr>';
}

async function exportCsv() {
  const data = await api("/api/export-csv", { method: "POST" });
  if (!data) return;
  if (!data.success) { toast(data.error || "Export failed", "err"); return; }
  const files = Object.entries(data.paths || {}).map(([table, path]) => {
    const filename = path.split("/").pop();
    return `<a href="/exports/${encodeURIComponent(filename)}" download>${table}.csv</a>`;
  }).join(" · ");
  toast("Export ready — check the Trades toolbar for download links", "ok");
  const holder = document.getElementById("exportLinks");
  if (holder) holder.innerHTML = files;
}

// ═══════════════════════════════════════════════════════════════════
// SIGNALS
// ═══════════════════════════════════════════════════════════════════
function toggleRejectedOnly() {
  state.signalsRejectedOnly = !state.signalsRejectedOnly;
  document.getElementById("rejectedOnlyChip").classList.toggle("on", state.signalsRejectedOnly);
  loadSignals();
}

async function loadSignals() {
  const qs = new URLSearchParams({ limit: "500", rejected_only: String(state.signalsRejectedOnly) });
  const data = await api(`/api/signals?${qs.toString()}`);
  if (!data) return;
  const tbody = document.querySelector("#signalsTable tbody");
  tbody.innerHTML = data.signals.length ? data.signals.map(s => `
    <tr>
      <td>${fmtTime(s.timestamp)}</td>
      <td>${esc(s.symbol)}</td>
      <td>${s.signal === "BUY" ? '<span class="tag buy">BUY</span>' : s.signal === "SELL" ? '<span class="tag sell">SELL</span>' : '<span class="tag hold">HOLD</span>'}</td>
      <td>${esc(s.grade || "—")}</td>
      <td>${fmtPct(s.confidence, 0)}</td>
      <td>${s.approved ? '<span style="color:var(--up)">yes</span>' : '<span style="color:var(--down)">no</span>'}</td>
      <td class="muted">${esc(s.rejection_reason || "—")}</td>
      <td>${esc(s.regime || "—")}</td>
    </tr>`).join("") : '<tr><td colspan="8" class="empty-state">No signals yet</td></tr>';
}

// ═══════════════════════════════════════════════════════════════════
// CANDIDATES / RANKING TRANSPARENCY
// ═══════════════════════════════════════════════════════════════════
async function loadCandidates() {
  const data = await api("/api/candidates");
  const el = document.getElementById("candidatesBody");
  if (!data || data.status === "no_cycle_completed_yet") {
    el.innerHTML = '<div class="empty-state">No cycle completed yet</div>';
    return;
  }
  const execRows = (data.executed || []).map(e => `
    <tr><td>${esc(e.symbol)}</td><td>${fmtNum(e.rank_score,1)}</td><td>${fmtPct(e.risk_pct_allocated)}</td>
    <td style="color:var(--up)">executed</td></tr>`).join("");
  const skipRows = (data.skipped || []).map(s => `
    <tr><td>${esc(s.symbol)}</td><td>${fmtNum(s.rank_score,1)}</td><td>—</td>
    <td style="color:var(--text-dim)">${esc((s.reasons||[]).join("; "))}</td></tr>`).join("");
  el.innerHTML = `
    <div class="card" style="margin-bottom:14px;">
      <div class="card-title">Cycle #${data.cycle_id} · scan order (randomized, documented)</div>
      <div class="badge-list">${(data.scan_order||[]).map((s,i) => `<span class="tag">${i+1}. ${esc(s)}</span>`).join("")}</div>
    </div>
    <div class="card">
      <div class="card-title">Ranked batch — ${data.tradeable_candidates} tradeable of ${data.cycle_candidates} evaluated</div>
      <div class="table-wrap"><table>
        <thead><tr><th>Symbol</th><th>Rank score</th><th>Risk allocated</th><th>Outcome</th></tr></thead>
        <tbody>${execRows}${skipRows || (execRows ? "" : '<tr><td colspan="4" class="empty-state">No tradeable candidates this cycle</td></tr>')}</tbody>
      </table></div>
    </div>`;
}

// ═══════════════════════════════════════════════════════════════════
// REPLAY
// ═══════════════════════════════════════════════════════════════════
async function loadReplay() {
  const id = document.getElementById("replayId").value.trim();
  const el = document.getElementById("replayBody");
  if (!id) { toast("Enter a trade ID first"); return; }
  const data = await api(`/api/replay/${encodeURIComponent(id)}`);
  if (!data) { el.innerHTML = '<div class="empty-state">Not found</div>'; return; }

  const t = data.trade || {};
  const exp = data.explanation;
  el.innerHTML = `
    <div class="grid cols-2">
      <div class="card">
        <div class="card-title">Trade #${t.id} — ${esc(t.symbol)}</div>
        <div class="explain-grid">
          <div class="explain-item"><div class="k">Direction</div><div class="v">${t.direction === 1 ? "LONG" : "SHORT"}</div></div>
          <div class="explain-item"><div class="k">Entry</div><div class="v">${fmtNum(t.entry_price,4)}</div></div>
          <div class="explain-item"><div class="k">Exit</div><div class="v">${t.exit_price ? fmtNum(t.exit_price,4) : "open"}</div></div>
          <div class="explain-item"><div class="k">Opened</div><div class="v" style="font-size:11px;">${fmtTime(t.time_open)}</div></div>
          <div class="explain-item"><div class="k">Result</div><div class="v">${t.result || "—"}</div></div>
          <div class="explain-item"><div class="k">Regime</div><div class="v">${esc(t.regime || "—")}</div></div>
        </div>
      </div>
      <div class="card">
        <div class="card-title">Reconstructed market state at entry
          <span class="muted" style="text-transform:none;">${esc(data.match_confidence)}${data.seconds_before_entry != null ? ` · ${Math.round(data.seconds_before_entry)}s before` : ""}</span>
        </div>
        ${exp ? `<div class="explain-grid">
            <div class="explain-item"><div class="k">Signal</div><div class="v">${esc(exp.final_signal||"—")}</div></div>
            <div class="explain-item"><div class="k">Grade</div><div class="v">${esc(exp.grade||"—")}</div></div>
            <div class="explain-item"><div class="k">Confidence</div><div class="v">${fmtPct(exp.confidence,0)}</div></div>
            <div class="explain-item"><div class="k">Regime</div><div class="v">${esc(exp.regime||"—")}</div></div>
            <div class="explain-item"><div class="k">HMM regime</div><div class="v">${esc(exp.hmm_regime||"—")}</div></div>
            <div class="explain-item"><div class="k">Final approved</div><div class="v">${exp.final_approved ? "yes" : "no"}</div></div>
          </div>`
        : '<div class="empty-state">No explanation log entry found near this trade\'s entry time</div>'}
      </div>
    </div>`;
}

// ═══════════════════════════════════════════════════════════════════
// ANALYTICS
// ═══════════════════════════════════════════════════════════════════
async function loadAnalytics() {
  const data = await api("/api/analytics");
  const el = document.getElementById("analyticsBody");
  if (!data) { el.innerHTML = '<div class="empty-state">—</div>'; return; }
  const kv = (obj) => Object.entries(obj || {}).filter(([k]) => !k.startsWith("_")).map(([k, v]) => `
    <div class="explain-item"><div class="k">${esc(k.replace(/_/g," "))}</div><div class="v">${typeof v === "number" ? fmtNum(v, 3) : esc(JSON.stringify(v))}</div></div>`).join("");
  el.innerHTML = `
    <div class="card" style="margin-bottom:12px;">
      <div class="card-title">Portfolio-wide performance</div>
      <div class="explain-grid">${kv(data)}</div>
    </div>
    <div class="card"><div class="card-title">Note</div><div class="muted">${esc(data._note || "")}</div></div>`;
}

// ═══════════════════════════════════════════════════════════════════
// READINESS
// ═══════════════════════════════════════════════════════════════════
async function loadReadiness() {
  const data = await api("/api/readiness");
  const el = document.getElementById("readinessBody");
  if (!data) { el.innerHTML = '<div class="empty-state">—</div>'; return; }
  const ready = data.ready === true;
  const checks = data.checks || data.requirements || {};
  const rows = Object.entries(checks).map(([k, v]) => {
    const pass = typeof v === "object" ? v.passed : !!v;
    const display = typeof v === "object" ? `${v.value ?? ""} ${pass ? "✓" : "✗"}` : (pass ? "✓" : "✗");
    return `<div style="display:flex;justify-content:space-between;padding:7px 0;border-bottom:1px solid var(--border);">
      <span class="mono">${esc(k.replace(/_/g," "))}</span>
      <span class="mono" style="color:${pass ? "var(--up)" : "var(--down)"}">${esc(String(display))}</span>
    </div>`;
  }).join("");
  el.innerHTML = `
    <div class="card kpi" style="margin-bottom:14px;max-width:280px;">
      <div class="card-title">Verdict</div>
      <div class="kpi-value ${ready ? "up" : "down"}">${ready ? "READY" : "NOT READY"}</div>
    </div>
    <div class="card">
      <div class="card-title">Requirements</div>
      ${rows || '<div class="empty-state">No requirement breakdown returned</div>'}
    </div>`;
}

// ═══════════════════════════════════════════════════════════════════
// HEALTH
// ═══════════════════════════════════════════════════════════════════
async function loadHealth() {
  const data = await api("/api/health");
  const el = document.getElementById("healthBody");
  if (!data) { el.innerHTML = '<div class="empty-state">—</div>'; return; }
  const p = data.portfolio || {};
  const drift = data.drift || {};
  const perSym = data.per_symbol || {};
  el.innerHTML = `
    <div class="grid cols-2" style="margin-bottom:14px;">
      <div class="card kpi">
        <div class="card-title">Portfolio health (worst-case)</div>
        <div class="kpi-value ${p.portfolio_health_score >= 60 ? "up" : "down"}">${fmtNum(p.portfolio_health_score, 1)}</div>
        <div class="kpi-foot">${p.worst_symbol ? `worst: ${esc(p.worst_symbol)} (${fmtNum(p.worst_symbol_score,1)})` : "—"}</div>
      </div>
      <div class="card kpi">
        <div class="card-title">Drift status (any-frozen = frozen)</div>
        <div class="kpi-value ${drift.frozen ? "down" : "up"}">${drift.frozen ? "FROZEN" : "OK"}</div>
        <div class="kpi-foot">conservative aggregate across all symbols</div>
      </div>
    </div>
    <div class="card">
      <div class="card-title">Per-symbol health</div>
      <div class="table-wrap"><table>
        <thead><tr><th>Symbol</th><th>Score</th><th>Drift frozen</th></tr></thead>
        <tbody>${Object.entries(perSym).map(([sym, h]) => `
          <tr><td>${esc(sym)}</td><td class="${h && h.latest_score >= 60 ? "num-up" : "num-down"}">${h ? fmtNum(h.latest_score,1) : "—"}</td>
          <td>${(drift.per_symbol||{})[sym]?.frozen ? '<span style="color:var(--down)">yes</span>' : '<span style="color:var(--up)">no</span>'}</td></tr>`).join("")}</tbody>
      </table></div>
    </div>`;
}

// ═══════════════════════════════════════════════════════════════════
// AI REVIEW
// ═══════════════════════════════════════════════════════════════════
async function loadAiReview() {
  const el = document.getElementById("aiReviewBody");
  el.innerHTML = '<div class="empty-state">Generating…</div>';
  const data = await api("/api/ai-report");
  if (!data) { el.innerHTML = '<div class="empty-state">Failed to generate</div>'; return; }
  el.innerHTML = `
    <div class="card" style="margin-bottom:10px;"><div class="muted">Saved to <span class="mono">${esc(data.saved_to || "")}</span> — paste this JSON into any external AI (Claude, GPT, etc.) for an independent review.</div></div>
    <div class="card"><pre class="mono" style="white-space:pre-wrap;font-size:11.5px;max-height:60vh;overflow-y:auto;">${esc(JSON.stringify(data.report, null, 2))}</pre></div>`;
}

// ═══════════════════════════════════════════════════════════════════
// ERRORS
// ═══════════════════════════════════════════════════════════════════
async function loadErrors() {
  const data = await api("/api/errors?n=300");
  const el = document.getElementById("errorsBody");
  if (!data) { el.innerHTML = '<div class="empty-state">—</div>'; return; }
  el.innerHTML = data.lines.length
    ? data.lines.map(l => `<div class="log-line ${l.includes("ERROR") ? "error" : l.includes("WARNING") ? "warn" : ""}">${esc(l)}</div>`).join("")
    : '<div class="empty-state">No warnings or errors logged yet</div>';
}

// ═══════════════════════════════════════════════════════════════════
// CONTROL — watchlist selection + start/stop
// ═══════════════════════════════════════════════════════════════════
const DEFAULT_WATCHLIST = [
  "BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT", "XRP/USDT",
  "DOGE/USDT", "ADA/USDT", "LINK/USDT", "AVAX/USDT", "SUI/USDT",
];

function initWatchlistChips() {
  const el = document.getElementById("watchlistChips");
  el.innerHTML = DEFAULT_WATCHLIST.map(sym => `<div class="chip on" data-sym="${sym}">${sym}</div>`).join("");
  DEFAULT_WATCHLIST.forEach(s => state.watchlistSelection.add(s));
  el.querySelectorAll(".chip").forEach(chip => {
    chip.addEventListener("click", () => {
      const sym = chip.dataset.sym;
      if (state.watchlistSelection.has(sym)) {
        state.watchlistSelection.delete(sym);
        chip.classList.remove("on");
      } else {
        state.watchlistSelection.add(sym);
        chip.classList.add("on");
      }
    });
  });
}

async function startScanner() {
  const watchlist = Array.from(state.watchlistSelection);
  if (watchlist.length === 0) { toast("Select at least one symbol", "err"); return; }

  const body = {
    watchlist,
    timeframe: document.getElementById("cfgTimeframe").value,
    initial_equity: Number(document.getElementById("cfgEquity").value),
    max_concurrent_positions: Number(document.getElementById("cfgMaxConcurrent").value),
    max_total_portfolio_risk_pct: Number(document.getElementById("cfgTotalRisk").value),
    max_risk_per_trade_pct: Number(document.getElementById("cfgTradeRisk").value),
    dry_run: document.getElementById("cfgDryRun").value === "true",
  };

  document.getElementById("startBtn").disabled = true;
  const data = await api("/api/start", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (data) {
    toast(data.message || "Scanner starting", "ok");
    document.getElementById("stopBtn").disabled = false;
  } else {
    document.getElementById("startBtn").disabled = false;
  }
}

async function stopScanner() {
  document.getElementById("stopBtn").disabled = true;
  const data = await api("/api/stop", { method: "POST" });
  if (data) {
    toast(data.note || `Scanner ${data.status}`, data.status === "stopped" ? "ok" : "");
    if (data.status !== "stopped") document.getElementById("stopBtn").disabled = false;
    else document.getElementById("startBtn").disabled = false;
  } else {
    document.getElementById("stopBtn").disabled = false;
  }
}

// ═══════════════════════════════════════════════════════════════════
// SOCKET.IO — live event stream (relayed from MultiSymbolScanner's
// own thread-safe queue by app.py; this page never talks to the
// scanner thread directly)
// ═══════════════════════════════════════════════════════════════════
function initSocket() {
  const socket = io();
  socket.on("scanner_event", (event) => {
    switch (event.type) {
      case "worker_starting":
      case "worker_started":
      case "worker_start_failed":
        refreshStatus();
        break;
      case "scanner_running":
        toast("Scanner is live — scanning has begun", "ok");
        refreshStatus();
        break;
      case "scanner_stopped":
      case "scanner_stopped_during_startup":
        toast("Scanner stopped");
        refreshStatus();
        break;
      case "cycle_scanning":
        refreshStatus();
        break;
      case "symbol_evaluated":
        if (state.lastStatus && state.lastStatus.symbols) {
          state.lastStatus.symbols[event.symbol] = event.status;
          renderHeatmap(state.lastStatus);
        }
        break;
      case "cycle_complete":
        refreshStatus();
        if (state.activeView === "overview") renderOverviewCycle(event);
        if (state.activeView === "candidates") loadCandidates();
        if ((event.executed || []).length > 0) {
          event.executed.forEach(e => toast(`Executed ${e.symbol} @ ${fmtPct(e.risk_pct_allocated)} risk`, "ok"));
          if (state.activeView === "trades") loadTrades();
        }
        break;
      case "milestone":
        toast(`Milestone: ${event.trades} closed trades (target ${event.target})`, "ok");
        break;
      case "scanner_error":
      case "cycle_error":
        toast(`Scanner error: ${event.detail}`, "err");
        refreshStatus();
        break;
      case "scanner_stopping_delayed":
        toast(event.detail, "");
        break;
      default:
        break;
    }
  });
}

// ═══════════════════════════════════════════════════════════════════
// INIT
// ═══════════════════════════════════════════════════════════════════
document.addEventListener("DOMContentLoaded", () => {
  initNav();
  initWatchlistChips();
  initSocket();
  refreshStatus();
  refreshModeBanner();
  loadOverview();
  setInterval(refreshStatus, 4000);
});
