> **NOT EVIDENCE FOR THIS CANDIDATE.** Inherited report. It states a Python 3.13.11 runtime (this release supports 3.12.x only), reports 11 skipped pyflakes checks, and
> claims public Kraken connectivity that RELEASE_NOTES of the same baseline said was never verified. None of it was reproduced for RC1; see VALIDATION_REPORT.md.

# QUANTEX Real Public-Market-Data Paper-Trading Validation Report

**Validation date:** 2026-09-19  
**Environment:** Linux, Python 3.13.11 runtime with the project's pinned dependency environment  
**Scope:** Separate real public market-data acquisition from 100% simulated paper execution. No live trading, private credentials, VPN, proxy, restriction bypass, or unsafe flag was used.

## 1. Executive result

The requested architecture is now operating:

```text
REAL PUBLIC MARKET DATA
        ↓
VALIDATION → FEATURES → MODEL TRAINING → REGIME / STRATEGY
        ↓
SIGNAL → RISK → PAPER ORDER → SIMULATED FILL
        ↓
POSITION → EQUITY → REALIZED P&L → DASHBOARD / LOGGING
```

The short real-market session completed the data, validation, feature, model, strategy, risk, and dashboard path against live public Kraken candles. The strategy produced `HOLD` on both evaluated cycles, so no qualifying paper order was created. This is an honest strategy result, not a failed pipeline and not a forced trade.

The execution lifecycle was verified separately with a controlled fixture. The fixture test completed `BUY → paper order → simulated fill → position → target close → equity/P&L → trade history`.

## 2. Required result categories

### REAL MARKET-DATA PAPER SESSION

- **Exchange/data source:** Kraken public OHLCV through the existing CCXT integration.
- **Symbol:** `BTC/USDT`.
- **Timeframe:** `5m`.
- **Candle fetch:** 600 candles; the configured minimum of 250 was preserved.
- **Data client:** `market_data_mode=public`, `testnet=false`, `dry_run=true`, `execution_backend=paper`.
- **Credentials:** none passed to the public paper data client.
- **Session:** one worker, approximately 329 seconds, two completed cycles.
- **Data/quality path:** public candles fetched and validated; the candle gate rejected the still-forming final candle on each evaluation rather than processing it.
- **Model/strategy:** initialized and trained through the intended pipeline; both evaluated signals were `HOLD`, grade `C`, with no qualifying trade.
- **Risk/account:** zero open positions, zero paper trades, equity `$10,000.00`, no error or permanent failure.
- **Dashboard/API:** startup returned HTTP 200; the dashboard/API reported Kraken, public data, paper execution, and `testnet=false`; the scanner stopped cleanly.

**Conclusion:** The real public-market-data paper session passed its available end-to-end pipeline. It did **not** produce a trade during the bounded observation window, and no trade was manufactured.

### CONTROLLED SIMULATION TEST

- **Fixture:** a 600-candle public Kraken snapshot held in the controlled test harness; no network call was used by the pipeline under test after the snapshot was obtained.
- **Signal:** explicit controlled `BUY` input to exercise the already-existing execution lifecycle; this was not presented as a live strategy signal.
- **Paper order:** `BrokerAdapter(mode="paper")`.
- **Simulated execution:** the existing normal execution simulator applied latency/slippage; the observed run logged a `0.175%` simulated slippage adjustment.
- **Position tracking:** actual simulated fill price and actual submitted, multiplier-adjusted size were recorded.
- **Close:** controlled fixture candle hit the target; position closed as `WIN`.
- **Result:** equity increased from `$10,000.00` to `$10,002.8556`; realized P&L was `+0.324732%`; trade history contained the closed paper trade.

**Conclusion:** The controlled paper-execution lifecycle passed independently. This result is deliberately separate from the real-market session.

### NETWORK-BLOCKED

- Binance Testnet returned HTTP 451 from this environment.
- Public Binance Spot also returned HTTP 451.
- No restriction bypass was attempted.
- Kraken was selected through the existing CCXT path because it was reachable, supported `BTC/USDT`, and returned more than the required candle minimum.

## 3. Root causes found

1. Paper execution was coupled conceptually and operationally to exchange testnet settings, which made a legitimate public read-only data path unavailable when Binance returned HTTP 451.
2. The new paper context initially collided with the established `execution_mode` configuration key. That key already controls the execution simulator profile (`optimistic`, `normal`, `stress`); overwriting it with `paper` was unsafe.
3. The paper/public data client could inherit API credentials from configuration unless the client explicitly withheld them in dry-run mode.
4. The dashboard and status surfaces did not consistently expose the distinction between public market data and simulated execution.
5. The execution path tracked the pre-multiplier intended size and intended entry after placing a simulated fill. That could make position accounting and realized P&L disagree with the actual simulated fill.
6. The existing security regression expected testnet mode for an unauthenticated paper start, which conflicted with the corrected public-data architecture.

## 4. Errors fixed

| File | Function/area | Problem | Correction | Verification |
|---|---|---|---|---|
| `quantex_engine.py` | `CONFIG`, `DataFetcher._init_ex` | Market-data transport and execution context were coupled; paper data could be interpreted as testnet data. | Added public market-data defaults, Kraken fallback selection, explicit `market_data_mode`, and paper `execution_backend`; sandbox is enabled only for explicit testnet data mode. | Focused public/paper test; real Kraken fetch; security suite. |
| `quantex_engine.py` | `DataFetcher._init_ex` | Paper/public clients could pass private credentials. | Credentials are not passed when the client is in dry-run paper mode. | Focused test confirms no `apiKey` or `secret` reaches the exchange constructor. |
| `quantex_engine.py` | diagnostics/startup messages | Logs did not identify both sides of the mode boundary. | Diagnostics and startup alert now report `EXECUTION=PAPER` and `MARKET_DATA=PUBLIC` (or the explicit alternative). | Real session logs. |
| `quantex_engine.py` | `_execute` | Position record used intended price and base size rather than the actual simulated fill and submitted size. | Position tracking and execution logging now use `sim_fill_price` and the multiplier-adjusted `units`. | Controlled lifecycle test confirms fill and tracked position match. |
| `app.py` | `/api/start`, `/api/config`, `/api/status` | API response and server floor did not expose the separated architecture cleanly. | Paper-only starts force `dry_run=true`, `market_data_mode=public`, `testnet=false`, and `execution_backend=paper`; API surfaces expose these fields. | Security suite and live dashboard API calls. |
| `multi_symbol.py` | scanner status | Scanner status omitted the paper backend context. | Added `execution_backend` to status summaries. | Real session `/api/status`. |
| `static/script.js`, `templates/index.html` | mode banner | UI could not clearly distinguish public data from simulated execution. | Added and populated a persistent `MODE: PAPER · MARKET DATA: PUBLIC · EXECUTION: SIMULATED` banner, including exchange name. | Dashboard startup and API smoke test. |
| `tests/test_public_paper_mode.py` | new focused regression | No focused guard existed for public paper construction. | Added checks for no sandbox, no credentials, explicit compatibility testnet mode, and default separation. | Passed. |
| `tests/test_security_fixes.py` | BUG-001 assertion | Old assertion required `testnet=true` for unauthenticated paper mode. | Updated expectation to public data, `testnet=false`, and paper backend. | Passed. |

No validation, risk, position, model, security, or candle-quality threshold was lowered.

## 5. Files changed

- `quantex_engine.py`
- `app.py`
- `multi_symbol.py`
- `static/script.js`
- `templates/index.html`
- `tests/test_public_paper_mode.py` (new)
- `tests/test_security_fixes.py`
- `STAGE_V_VALIDATION_REPORT.md` and `.json` (generated validation artifacts)
- This report

The original source archive was preserved unchanged. Runtime databases, model artifacts, logs, caches, and the temporary dependency environment are not part of the source changes.

## 6. Test results

| Test area | Result |
|---|---|
| `verify_installation.py` | PASS |
| `setup_check.py` | PASS |
| `verify_install.py` | PASS |
| AST parsing | 11 PASS |
| Python compilation (`compileall`) | PASS |
| `tests/test_data_acquisition.py` | PASS — 13 test functions |
| `tests/test_feature_selection_leak.py` | PASS |
| `tests/test_historical_dataset_loader.py` | PASS |
| `tests/test_rs1_stabilization.py` | PASS |
| `tests/test_public_paper_mode.py` | PASS |
| `tests/test_security_fixes.py` | PASS |
| Stage V parity validation | 11/11 parity checks; overall 20 passed, 0 failed |
| Stage V optional pyflakes checks | 11 skipped because `pyflakes` is not installed; not counted as pass or failure |
| Public Kraken connectivity through QUANTEX `DataFetcher` | PASS — 600 `BTC/USDT` 5m candles |
| Dashboard startup and API smoke test | PASS — HTTP 200 and clean stop |
| Controlled paper lifecycle | PASS |

## 7. Model and training result

The real session used the intended training path rather than a shortcut. It initialized the feature engine, trained the configured model/ensemble, initialized regime specialists and walk-forward validation, and reached the worker `ready` state. No training exception, exchange fetch error, permanent failure, or suppressed error was observed.

The bounded run was a pipeline validation, not a profitability study. No claim is made about predictive edge, profitability, or readiness for real trading.

## 8. Paper-account result

### Real session

- Initial/current equity: `$10,000.00`
- Open positions: `0`
- Closed paper trades: `0`
- Realized P&L: `$0.00`
- Signal outcome: `HOLD`, no qualifying trade

### Controlled simulation

- Initial equity: `$10,000.00`
- Simulated target outcome: `WIN`
- Final equity: `$10,002.8556`
- Realized P&L: `+0.324732%`
- Open positions after close: `0`
- Closed trade history: `1`

## 9. Safety verification

- Paper mode uses the local `BrokerAdapter` paper path; it does not submit exchange order requests.
- `RealBroker` remains intentionally unavailable in this build.
- Public paper data construction does not pass credentials.
- An unauthenticated request attempting `dry_run=false` is forced back to paper/public mode by the server.
- The exchange sandbox is not enabled in public mode.
- Binance HTTP 451 was reported and handled by selecting a legitimate existing public provider, not bypassed.
- No fake live-market signal was generated. The real session reported `HOLD`.
- The controlled BUY was clearly isolated as a controlled simulation test.
- No safety or validation threshold was reduced.

## 10. Remaining blockers and limitations

1. Binance Testnet and Binance Spot remain **NETWORK-BLOCKED** with HTTP 451 in this environment.
2. `pyflakes` is not installed, so the Stage V pyflakes checks remain skipped. AST, compilation, imports, regression, security, and runtime checks passed.
3. The real-market observation window was intentionally short. It proves operation and honest no-trade behavior, not statistical performance or readiness for deployment.
4. Real-money execution remains out of scope and must not be enabled as part of this validation.

## 11. Exact next step

Review this validation and, if further evidence is wanted, run a longer bounded **paper-only** observation period on Kraken public data while keeping the same thresholds and recording signals; do not move to live execution or model optimization.