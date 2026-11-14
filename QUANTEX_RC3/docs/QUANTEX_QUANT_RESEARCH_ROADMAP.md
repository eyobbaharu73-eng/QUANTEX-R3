# QUANTEX Quantitative Research Roadmap

Basis: the actual RC2 code (`quantex_engine.py`, 76 classes, ~12,900 lines; `multi_symbol.py`; `app.py`). Written AFTER the repair pass; it adds **no** indicators, models or strategies.
Purpose: find out, with evidence, whether QUANTEX has a defensible, repeatable edge on BTC/USDT after realistic costs. It does not assume it does, it does not promise
profitability, and it makes no comparison with any professional firm.

**Ground rules (apply to every stage)**
1. Gates are written down BEFORE results are seen (section E) and are not edited afterwards.
2. Every configuration tried is counted (`N_trials`) and reported; selection effects are corrected, not ignored.
3. Time-ordered data only. No shuffling. Anything fitted (features, selection, calibration, thresholds, regime models) is fitted on training data only.
4. The final holdout is opened once. If it is opened twice it is burned and a new one must be collected forward in time.
5. Costs and delay are always on. A result without costs is not a result.
6. A component without a measured contribution is removed or left disabled.

---

## A. Reconstruct the real strategy

### A1. What is actually deployed (from the code, in execution order)
`SymbolWorker.evaluate()` -> `QuantexUltimate._run_pipeline()` on CLOSED candles only (`_CandleGate`):

| # | stage (class) | what it does | hand-set parameters seen in code |
|---|---|---|---|
| 1 | NewsEventShield | hard block around scheduled events | window sizes |
| 2 | MarketDriftEngine | freezes trading on detected drift | thresholds |
| 3 | CrossAssetIntelligence | cross-asset risk-off penalty on BUY confidence (30-min cache) | penalty size |
| 4 | HMMRegimeEngine + AdaptiveRegimeSwitcher (3-vote) | regime label + confidence | vote thresholds |
| 5 | MicrostructureEngine / V2 | order-flow style features merged into "intel" | several |
| 6 | MTFAnalyzer | higher-timeframe trend/structure | weights |
| 7 | MarketIntelligence (funding, open interest) | external data | weights |
| 8 | MetaModel (XGBoost + RandomForest, `FeatureSelector`, `ProbabilityCalibrator`) | direction probability; label `close[t+LOOKAHEAD] > close[t]` with **`LOOKAHEAD = 1`**, 15 % holdout | `n_splits=5`, `HOLDOUT_FRAC=0.15` |
| 9 | EnsemblePredictionEngine (XGB, RF, LightGBM, Logistic, dynamic weights) | second probability; overrides direction if models disagree | `min_model_agreement=0.60` |
| 10 | AdaptiveBrain / ConsensusGate / DynamicWeightManager | combines votes into `final_signal`, `confidence` | many weights |
| 11 | MetaLabeler | approve/reject gate | threshold |
| 12 | Gates | `min_confidence=65`, `trade_quality_threshold=70`, `min_grade="A"`, `rr_minimum=1.5`, ExecutionIntelligenceEngine score, PortfolioExposureGuardian | all hand-set |
| 13 | RiskManager / PositionSizer / BayesianPositionSizer | ATR stop `atr_sl_multiple=2.0`, target = stop x R:R, `risk_pct=1 %`, Kelly cap, `max_position_pct=5 %` | hand-set |
| 14 | ExecutionSimulator + BrokerAdapter (RC2: fail-closed) | slippage + fee (`bt_commission=0.1 %`), paper fill | mode tiers |
| 15 | `_check_active_trade` / `_resolve_exit` | first-touch, stop-priority exit | - |

### A2. Discrepancies and risks to investigate FIRST (hypotheses, not conclusions)
1. **Label vs decision mismatch.** The models are trained to predict next-bar direction (`LOOKAHEAD=1`), but trades are ATR-bracket trades (2 ATR stop, ~3 ATR target) held for many bars, with 0.1 % fee per side. A next-bar direction label is not cost-aware and is not the quantity being traded.
2. **Cost wall at 5 m.** Round-trip cost = 2 x 0.1 % fee + slippage (model: ~0.03-0.1 % per side). If BTC 5-minute ATR is of the order of 0.1-0.25 % of price (assumption to measure), a 3-ATR target is ~0.3-0.75 %, i.e. costs could consume a large share of the gross target. Measure gross vs net edge per timeframe (5 m, 15 m, 1 h, 4 h) before anything else.
3. **Tiny training windows.** `candle_limit` 600-700 and `min_candles` 250: about 2 days of 5-minute data (or 10-29 days at 1 h) to fit ~33 selected features. Evaluate learning curves; expect high variance.
4. **Three probability sources** (MetaModel, Ensemble, MetaLabeler) with overlapping inputs: possible duplicated information and overlapping-gate "AND" that over-filters. Needs ablation.
5. **Unused or inert components.** The code itself documents that `AdaptiveRegimeSwitcher`'s specialist direction is not used in the live decision. Inventory every module that is constructed but does not change `final_signal`, `confidence`, sizing or a gate; candidates for removal.
6. **Research vs production path.** `Backtester.walk_forward(df, _pipeline, n_windows=3)` (3 windows) must be shown to call the same decision code with the same cost model as production; otherwise backtest numbers do not describe deployed behaviour.
7. **External-data dependencies** (funding/OI, news, cross-asset) are failure modes and are not in a reproducible historical dataset yet.
8. **Cold-start sizing** was a real defect found in RC2 (observed win rate 0/0 sized positions to ~0). Any past paper P&L produced before RC2 is not representative of a sized system.

### A3. Deliverable and exit criteria
- `STRATEGY_MAP.md`: every parameter in the deployed path with value, origin (default / hand-tuned / learned), the code line, and a keep / ablate / remove hypothesis.
- **Exit:** 100 % of gates and weights catalogued; a frozen **replay harness** reproduces the production decision (signal, confidence, size) on >= 10,000 recorded candles with >= 99.9 % decision parity against the live code path; the list of inert modules is signed off.

---

## B. Build a reliable research dataset (BTC/USDT only, one venue first)

1. **Scope:** BTC/USDT on the configured exchange only. No new assets until section E gates are passed for BTC.
2. **Source and provenance:** download public OHLCV (read-only endpoints), store the **raw, immutable** files with fetch time, exchange, symbol, timeframe, API version and SHA-256. Never edit raw files; all cleaning produces a new versioned file.
3. **Timestamps:** UTC; one convention (candle OPEN time); verify the exchange's convention against a sample.
4. **Completeness:** target >= 3 years of 1-minute data aggregated to 5 m/15 m/1 h/4 h by the project's own aggregator (single code path), or >= 2 years native 5 m if 1 m is unavailable. Expected-candle-count check per day; every gap listed.
5. **Missing-data policy:** never forward-fill prices into features or labels. Gaps > 1 candle are marked; windows containing gaps are excluded from training with an embargo equal to the longest feature lookback. Duplicates dropped with a log; zero-volume and OHLC-inconsistent bars quarantined, not silently repaired.
6. **Candle completion:** the dataset contains only closed candles; the replay uses the same closed-candle rule as `_CandleGate`.
7. **Look-ahead prevention (tested, not assumed):** features at time t use data up to and including the close of t; labels may use t+1 onward but live in a separate column; **perturbation test** - altering any row after t must not change any feature at t (automated); purge + embargo >= max(label horizon, feature lookback) at every split boundary.
8. **Splits (chronological):** research window -> walk-forward windows -> **final holdout = most recent 6 months, frozen and touched once**.
- **Exit:** `DATASET_MANIFEST.json` (hashes, coverage, gap list); automated checks: 0 duplicate timestamps, gap rate <= 0.1 %, perturbation test passes for every feature in `FEATURE_COLS`, and the same dataset hash reproduces the same features bit-for-bit on a second machine.

---

## C. Simple baselines under one fair framework

All candidates run in the SAME simulator: signal on candle close t, fill at the next observable price with the RC2 cost model (fee 0.1 %/side, `ExecutionSimulator` slippage with ATR/close), one position at a time, no pyramiding, identical risk sizing (1 % of equity at the stop), identical data, identical splits, identical number of tuned parameters (<= 2 per baseline, tuned on training windows only). Timeframes evaluated: 15 m, 1 h, 4 h (5 m reported only to measure the cost wall).

| candidate | entry | exit | holding | note |
|---|---|---|---|---|
| **T: trend following** | long when EMA(50) > EMA(200) and close > EMA(50); flat otherwise | EMA cross back or 3 x ATR trailing stop | days | symmetric short variant evaluated separately |
| **B: breakout / pullback** | close above the 20-bar Donchian high with ATR(14)/close above its 100-bar median; pullback variant: re-entry at EMA(20) in an established breakout | 2 x ATR stop, 3 x ATR target or opposite channel break | hours-days | one definition fixed in advance |
| **M: mean reversion** | z-score of close vs 20-bar mean <= -2 in a non-trending state (ADX < 20 measured by a classifier that is NOT QUANTEX's regime engine) | return to mean, or 1.5 x ATR stop, or 12-bar time stop | hours | long-only first |
| **Q: QUANTEX as deployed (RC2)** | frozen deployed pipeline, retrained walk-forward inside each training window | its own bracket | its own | uses the replay harness from A3 |
| **H: hybrid** | only if T and M each show positive net expectancy individually: T filter + M pullback entry | combined | - | otherwise not evaluated |

**Exit:** all candidates produce trade lists with identical schema; each baseline's gross and net expectancy, trade count and exposure are reported for each timeframe; the run is reproducible from the dataset hash and a git/file hash of the code.

---

## D. Validate the complete deployed pipeline

1. **Walk-forward (chronological, no shuffling):** rolling windows, e.g. train 12 months -> test 1 month -> step 1 month. **Everything is refit inside each training window:** feature selection, scaler, models, calibrator, regime models, threshold choices. Nothing is carried over from a later period.
2. **Purge and embargo** at every boundary >= max(label horizon, feature lookback). The existing leak tests (`test_feature_selection_leak`, `test_lookahead_integrity`) become permanent gates and are extended to the walk-forward driver.
3. **Final holdout** opened once, after all design decisions are frozen and recorded (file hash).
4. **Multiple testing:** count every configuration (`N_trials`). Report the Deflated Sharpe Ratio and a reality-check / SPA style test against the baseline set; Bonferroni-adjusted p-values for any claim about a single component.
5. **Costs and delay:** fee 1x, plus sensitivity at 0.5x, 1.5x, 2x, 3x costs and at 0, 1, 2 bars of entry delay (RC2 delay model: observed post-delay price). Report the break-even cost multiple.
6. **Uncertainty:** block-bootstrap (block length >= the longest holding period) 95 % intervals for net expectancy, profit factor, Sharpe, max drawdown. No point estimate without an interval.
7. **Regime-specific reporting:** volatility terciles (by ATR/close) and trend/range as defined by an external, pre-registered rule; report trade count and expectancy per regime; no regime with fewer than 30 trades is interpreted.
- **Exit:** a reproducible `WALKFORWARD_REPORT` for Q and each baseline with every item above, produced by one command from the dataset hash.

---

## E. Honest comparison and release gates (fixed before results)

**Metrics:** net expectancy per trade (% and R), profit factor, max drawdown and time-to-recover, turnover, total cost drag as a share of gross edge, Sharpe and Sortino (annualised by observed trade frequency, not a calendar assumption), calibration (Brier score vs the constant-prior Brier score; expected calibration error), sample size, regime stability, bootstrap intervals. **Win rate is reported but is never a gate.**

**Gates for "QUANTEX has a candidate edge" (all must hold on the walk-forward out-of-sample AND on the holdout):**
1. >= 300 out-of-sample trades (>= 100 in each regime that is claimed to work).
2. Net expectancy > 0 with the **lower** 95 % bootstrap bound > 0.
3. Profit factor lower bound >= 1.15; Deflated Sharpe probability >= 0.95.
4. Max drawdown <= the pre-declared risk budget (default 20 %) and a drawdown-recovery bound.
5. Still positive net expectancy at **2x costs** and at **1 bar** of entry delay.
6. Beats the best simple baseline on net expectancy with a paired-bootstrap interval that excludes 0.
7. Calibration: Brier score better than the constant-prior Brier by a pre-declared margin; ECE <= 0.05.
8. Cost drag < 50 % of gross edge.
9. Positive net expectancy in >= 2 of 3 volatility regimes, none with a statistically significant loss.

If any gate fails the finding is "no demonstrated edge" - an acceptable and useful result. Redesign restarts at section A with a new holdout.

---

## F. Add complexity only with evidence

Start from the **minimal QUANTEX**: one calibrated model + ATR bracket + the risk limits. Add ONE block at a time (HMM regime, MTF, SMC/market-structure, ensemble, meta-labeler, microstructure V1/V2, news shield, cross-asset, drift engine, quality scorer, execution-intelligence gate). A block is kept only if its record shows:

| required for every proposal | |
|---|---|
| hypothesis | what mechanism it exploits and why costs do not erase it |
| baseline | the exact system it is compared against |
| ablation | the system with the block removed / disabled |
| out-of-sample result | walk-forward + holdout contribution with intervals |
| cost sensitivity | contribution at 1x and 2x costs |
| complexity justification | contribution > noise (interval excludes 0) and > operational risk |

Operational-risk register: every external dependency (funding/OI, news, cross-asset, network) is a failure mode in a 24/7 system; each must show a measured contribution to be allowed to stay. **Exit:** every component marked KEEP (with evidence) or REMOVE/DISABLE; the production path contains only KEEP components.

---

## G. Forward paper trial (only after sections D-E pass)

1. **Freeze** code + parameters (hash recorded). Any change restarts the trial.
2. **Duration and size:** >= 12 weeks and enough trades for the claim. Power guide: to detect a true expectancy of 0.2 R with a per-trade standard deviation of ~1.2 R at 80 % power, one-sided 5 %, n ~ ((1.645+0.84) x 1.2 / 0.2)^2 ~ 220 trades; for 0.1 R, n ~ 890. Declare the target before starting.
3. **Logging (per candle and per decision):** data hash, closed-candle timestamp, features hash, model version, every gate value, signal/HOLD reason, simulated fill (basis price, slippage components, fee), position, equity, halt events, errors. RC2 already writes execution rejections and halt transitions to JSONL.
4. **Discrepancy analysis (weekly):** compare each simulated fill with the observed next-available price (the RC2 observation mechanism) to calibrate the slippage model; replay the same period offline and require identical decisions; reconcile equity from the trade ledger.
5. **Stopping conditions (pre-registered):** drawdown beyond the risk budget; lower 95 % bound of expectancy below the floor after >= 100 trades; any data-quality breach (gap rate, stale data); any unexplained decision mismatch between live and replay; any execution-safety incident.
6. **Exit:** realised net expectancy inside the historical interval; modelled costs within 25 % of observed; zero unexplained discrepancies; then - and only then - a human decision on the next step. Still paper-only.

---

## Stage plan (priority order)

| stage | work | measurable exit |
|---|---|---|
| 0 | Windows smoke test of RC2 (BTC/USDT 5 m, public data, paper) | connectivity PASS, >= 3 closed candles processed, truthful stop/restart, logs attached |
| 1 | Dataset (B) | manifest + automated leakage/perturbation tests pass |
| 2 | Strategy map + replay parity (A) | 100 % catalogued; >= 99.9 % decision parity on >= 10,000 candles |
| 3 | Baselines (C) with the cost wall measured | reproducible trade lists; gross/net per timeframe |
| 4 | QUANTEX walk-forward + holdout (D, E) | gates evaluated once; verdict recorded either way |
| 5 | Ablations (F) | every component KEEP/REMOVE with evidence |
| 6 | Forward paper trial (G) | section G exit criteria |
| 7 | Decision review | written go / no-go; nothing is promised in advance |
