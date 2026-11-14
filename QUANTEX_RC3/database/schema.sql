-- database/schema.sql
-- Extracted VERBATIM from quantex_engine.py's TradeDatabase._create_schema()
-- (lines ~9760-9800 of the uploaded, RS-1-patched quantex_engine.py).
-- This is not a redesigned/idealized schema -- it is exactly what the
-- running code creates. If this file and the code ever disagree, trust
-- the code; re-extract this file from it, don't hand-edit either in
-- isolation.
--
-- Lives in brain_data/quantex_trades.db at runtime (SQLite, WAL mode).

CREATE TABLE IF NOT EXISTS trades (
    id              TEXT PRIMARY KEY,
    symbol          TEXT,
    time_open       TEXT,
    time_close      TEXT,
    direction       INTEGER,
    entry_price     REAL,
    exit_price      REAL,
    confidence      REAL,
    regime          TEXT,
    strategy_version TEXT,
    risk_score      REAL,
    result          TEXT,
    profit_loss_pct REAL,
    execution_mode  TEXT,
    slippage_pct    REAL,
    -- paper-accounting columns (additive migration in TradeDatabase._create_schema;
    -- rows written before this release have NULL here)
    size_units      REAL,
    stop_price      REAL,
    target_price    REAL,
    entry_fee       REAL,
    exit_fee        REAL,
    gross_pnl       REAL,   -- (exit_fill - entry_fill) * size * direction
    net_pnl         REAL,   -- gross_pnl - entry_fee - exit_fee   (USD)
    exit_reason     TEXT,   -- 'TP' | 'SL'
    exit_slippage_pct REAL
);

CREATE TABLE IF NOT EXISTS signals (
    id              TEXT PRIMARY KEY,
    timestamp       TEXT,
    symbol          TEXT,
    signal          TEXT,
    confidence      REAL,
    grade           TEXT,
    approved        INTEGER,
    rejection_reason TEXT,
    regime          TEXT,
    exec_score      REAL,
    quality_score   REAL
);

CREATE INDEX IF NOT EXISTS idx_trades_time ON trades(time_open);
CREATE INDEX IF NOT EXISTS idx_signals_time ON signals(timestamp);
