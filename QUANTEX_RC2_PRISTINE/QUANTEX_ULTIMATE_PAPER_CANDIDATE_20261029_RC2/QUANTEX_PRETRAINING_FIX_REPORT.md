# QUANTEX — Pre-Training Blocker Fix + Data Acquisition Gate: Final Report

Scope honored throughout: no model was trained on real data, no order-placement code was
executed, no synthetic data was downloaded or presented as real, and this session stopped
before proceeding to acquisition or training.

---

## 1. FeatureSelector leak — exact location, exact fix, regression tests, before/after

**Exact source location (confirmed by direct execution, not just reading):**
- `MetaModel.train()`, `quantex_engine.py` — `self.feat_selector.update(df, FEATURE_COLS)` ran
  on the full, unsplit `df`, before `time_ordered_holdout_split()` carved off the final 15%.
- `MetaModel.update()` — identical pattern, and one layer deeper than previously reported:
  `update()`'s own direct call *and* its nested `self.train(df.tail(600))` call both leaked,
  meaning the retrain path leaked twice per invocation, not once.
- `FeatureSelector.compute_ic()` computes Spearman correlation between every `FEATURE_COLS`
  member and the forward return over whatever `df` it's handed — it has no train/holdout
  awareness of its own; that responsibility belongs entirely to the caller.
- `WalkForwardValidationEngine` confirmed unaffected — its source contains no reference to
  `feat_selector`/`FeatureSelector` at all (directly verified via `inspect.getsource`, now a
  permanent regression test).

**Exact fix:** in both `MetaModel.train()` and `MetaModel.update()`, the chronological
train/holdout boundary is now computed *first*, using a single named `HOLDOUT_FRAC = 0.15`
constant, and `FeatureSelector` receives only `df.iloc[:train_boundary]`. The same constant is
used for the real `time_ordered_holdout_split(X, y, holdout_frac=HOLDOUT_FRAC)` call a few lines
later in `train()`, so the pre-computed boundary and the real split can never drift apart in a
future edit — this is enforced by a permanent regression test that inspects the method's source.
No model architecture, scaler behavior, or trading logic was touched.

**Regression tests (new file: `tests/test_feature_selection_leak.py`, 15 checks, all passing):**
- The exact adversarial scenario requested: a real `FEATURE_COLS` member (`dist_from_high`) set
  to near-zero correlation with the forward label in the first 85% and strong deterministic
  correlation only in the final 15%. **Before the fix, this feature was selected** (IC=0.0869,
  measured over the leaked full df). **After the fix, it is not** (IC=0.0079, matching the
  genuine train-only signal of 0.0102 computed independently as a fixture sanity check — both
  comfortably below the 0.02 selection threshold).
- A feature with genuine, consistent predictive power across the *entire* series (not just one
  window) is still selected after the fix — confirms this isn't a blunt instrument that breaks
  legitimate selection.
- `time_ordered_holdout_split`'s own boundary math, partition completeness, and chronological
  ordering are unchanged.
- The scaler is still fit only on the training slice (checked via its post-fit `center_`
  attribute's feature count matching the selected feature count).
- `WalkForwardValidationEngine` confirmed untouched by source inspection.
- The `HOLDOUT_FRAC` constant is confirmed to be a single shared value, not two independently
  hardcoded `0.15` literals that could silently diverge later.

**Before/after, run against the identical adversarial fixture:**

| | Before fix | After fix |
|---|---|---|
| Probe feature's measured IC | 0.0869 | 0.0079 |
| Probe feature selected | **True** | **False** |

**One incidental fix made along the way (not part of the leak, flagged separately):**
`tests/test_data_acquisition.py`'s own success message (`"RESULT: ALL 12 TESTS PASSED"`) didn't
contain the literal substring `stage_v_validation.py`'s regression-test detection greps for
(`"ALL TESTS PASSED"` — broken by the embedded `12`), so the validation harness reported a false
FAIL for a file that genuinely passes. Two-line fix, unrelated to model/trading logic, restores
the validation pipeline's own trustworthiness (the same category of issue as the pyflakes
false-pass bug fixed in the prior remediation pass).

---

## 2. Training ingestion path — the complete trace

```
RAW CSV  →  [NO LOADER EXISTS YET — see below]
             ↓
DataFrame (OHLCV, UTC tz-aware DatetimeIndex, float64) -- this is what a future
             loader would need to produce; it's exactly historical_data_acquisition.py's
             own output schema, by design.
             ↓
DataIntegrityEngine.validate()  --  price sanity, duplicates, ordering, gaps,
             volume anomalies. NOTE: DataValidator (a separate, simpler class)
             is NOT part of this path for historical data -- its staleness
             check compares the last row against pd.Timestamp.utcnow() (live
             wall-clock time), which would incorrectly flag any historical
             dataset as "stale." Confirmed this is why the acquisition script
             correctly built on DataIntegrityEngine instead.
             ↓
FeatureEngine.build(df)  --  EMA20/50/200, RSI, MACD, ATR, Bollinger, volume
             ratios, session flags, candle structure. Ends in df.dropna(),
             which is exactly where warm-up rows disappear: EMA200 is the
             longest lookback in FEATURE_COLS, so the first ~200 rows are
             dropped here. This confirms (by tracing the actual code, not
             just the audit's estimate) the acquisition script's own
             MIN_CANDLES_BARE_MINIMUM=400 figure (200 warm-up + 200 train
             floor) is grounded in the real pipeline.
             ↓
RegimeEngine.detect(df)  →  SMCEngine.detect(df)  --  confirmed as two
             separate classes chained in this exact order (traced directly
             from the live engine's own per-candle pipeline, quantex_engine.py
             ~3694-3696), producing adx/regime_score and
             smc_bull_score/smc_bear_score/bos_*/fvg_*/liq_sweep_* respectively.
             ↓
Label generation: tgt = (df["close"].shift(-lookahead) > df["close"]).astype(int)
             -- a simple next-bar-direction binary label, computed inside
             MetaModel._prep(), not upstream.
             ↓
Train/holdout split: time_ordered_holdout_split(), final 15% by row count,
             requires >=50 rows on each side or raises (no silent
             near-empty-holdout fallback).
             ↓
FeatureSelector  --  NOW correctly sees only the pre-holdout slice (Phase A fix).
             ↓
Scaler (RobustScaler) + XGBClassifier + RandomForestClassifier  --  confirmed
             fit only on X_train, unaffected by this fix, unchanged from the
             prior review's own finding.
             ↓
Validation: fold CV (in-sample-consistent) + genuine held-out scoring
             (holdout_accuracy) -- now free of the Phase A leak.
```

**Row-loss points, precisely:** (1) `FeatureEngine.build()`'s trailing `dropna()` — ~200 rows
at the start, from the EMA200 warm-up. (2) `_prep()`'s target-NaN filter — the last `lookahead`
row(s), since the forward-shifted target is undefined there. (3) `_prep()`'s own explicit
"drop last row" anti-leakage line — one more row. None of these introduce or hide gaps; they're
all well-understood, intentional exclusions at the start or end of the series, not the middle.

**Whether any future information can enter features or labels, beyond the leak just fixed:**
checked `FeatureEngine`, `RegimeEngine`'s ADX/regime-score computation, and `SMCEngine`'s
signature (structure/liquidity-sweep detection) — all use only `.rolling()`, `.ewm()`, `.diff()`,
and `.shift()` with **positive** or default (backward-looking) arguments; the only
forward-looking (`.shift(-N)`) operation anywhere in this traced path is the label itself
(`_prep()`'s `tgt`) and the leak that's now fixed. No other forward-shift was found in this
pass — this was a targeted check during this audit, not an exhaustive rewrite of Phase 9's
still-open per-model leakage/look-ahead audit from the prior remediation session.

**No loader exists yet — confirmed independently:** zero `read_csv`/`read_parquet`/DB-backed
OHLCV path anywhere in `quantex_engine.py` or `multi_symbol.py` (directly grepped, not assumed).
Wiring a saved CSV through `FeatureEngine → RegimeEngine → SMCEngine → MetaModel.train(df)` is
genuinely next-phase work — this session did not build it, per Phase B's own "audit, don't
modify" instruction, and no blocker was found that would have required touching it.

---

## 3. Acquisition tool review — is the downloader genuinely ready for your PC?

Verified directly, not just re-read: copied `historical_data_acquisition.py` and its tests
alongside the **current, fully-remediated** `quantex_engine.py`/`multi_symbol.py` (from the
16-phase remediation pass earlier in this engagement, not the version the acquisition script was
originally written against) and ran the real test suite. **All 12 test functions / 29 checks
pass**, including proof of genuine (not mocked) integration: the malformed-price test's log
output exactly matches this session's own `DataIntegrityEngine` wording, confirming the script
calls the real, current validator.

Checklist, all confirmed by direct code reading:
- Binance SPOT — `MARKET = "spot"`, hardcoded, documented as deliberate (never futures).
- BTC/USDT, 1h primary + 15m/4h MTF — sourced from `qe.CONFIG`, not re-hardcoded.
- Pagination — cursor-based (`since_ms` advances by `last_ts + interval_ms` each page).
- Rate limiting — `time.sleep(max(ex.rateLimit, 200) / 1000.0)` between pages.
- Chronological ordering — `df.sort_index(inplace=True)` after every fetch and after every
  resume-merge.
- Duplicate handling — `df[~df.index.duplicated(keep="last")]`, both on raw fetch and on
  resume-merge.
- Gap detection — delegated to `DataIntegrityEngine.validate()`, plus an acquisition-only
  interval-conformance percentage on top.
- NaN/Inf detection — this session's own Phase 7 fix to `DataIntegrityEngine.validate()`
  (`.isna().any(axis=1)` + `np.isfinite()` check) is what this script now inherits, closing a
  gap that didn't exist when the acquisition script was first written.
- OHLC validity — `high < low`, `<=0`, NaN, infinite all rejected (via the same, now-fixed,
  shared validator).
- Negative volume — acquisition-specific check, rows dropped (not just flagged, unlike a live
  single-batch caller).
- Future timestamps — acquisition-specific check, rows dropped.
- Forming-candle exclusion — delegates to the real `multi_symbol._CandleGate`, same "closed"
  definition as the live engine, not a second one.
- Manifest generation — `Manifest` dataclass, JSON, includes first/last timestamp, row count,
  gaps, duplicates, invalid rows, excluded forming candle, source, severity, history status,
  SHA256.
- SHA256 checksum — deterministic (canonical CSV bytes, fixed float format, fixed timestamp
  format) — verified: identical data produces identical hash, different data produces a
  different hash, confirmed by test.
- Resumability — `since_ms` derived from the last on-disk timestamp + one interval when
  `--no-resume` isn't passed; re-running only fetches new candles.

**Can it accidentally create a dataset that looks valid but has missing intervals?** No —
verified directly: `DataIntegrityEngine.validate()`'s gap check plus this script's own
interval-conformance percentage both run unconditionally and are recorded in the manifest and
printed to console; nothing here silently fills a gap with fabricated OHLCV. A gapped dataset
gets a non-clean `severity` and a nonzero `gaps_found` in its manifest — it is reported, never
hidden.

**Verdict: genuinely ready for your PC**, pending only the network access this sandbox doesn't
have.

---

## 4. Current regression results (this session, all genuinely re-run)

| Suite | Result |
|---|---|
| `tests/test_rs1_stabilization.py` | 202/202 |
| `tests/test_security_fixes.py` | 36/36 |
| `tests/test_data_acquisition.py` | 12 functions / 29 checks, all pass |
| `tests/test_feature_selection_leak.py` (new) | 15/15 |
| `stage_v_validation.py` | 23/23, 0 skipped |

**288 total checks, all genuinely passing**, against the actual current source tree.

---

## 5. Remaining blockers

- **Network (the real one):** this sandbox cannot reach Binance — confirmed again this session
  by the same restriction as before. Run the acquisition command below on your own machine.
- **No historical-data loader:** confirmed, unbuilt, correctly out of scope for this phase.
- **The Phase 9 per-model leakage/look-ahead-bias audit** from the prior remediation session
  remains only partially done (this session added one targeted check — no other `.shift(-N)`
  calls exist in the traced feature/regime/SMC path — but a full audit of all ~70 model classes
  was not repeated here).
- **Live connectivity has still never been tested by anyone, in any session.**

---

## 6. Exact command for your PC

```
python3 historical_data_acquisition.py --symbol BTC/USDT --timeframes 1h,15m,4h --months 24
```
(Run from the project root, alongside `quantex_engine.py` — both files must be there for the
imports to resolve. `pip install ccxt numpy pandas` first if not already present; `pyarrow` only
if you want `--format parquet` instead of the CSV default.)

## 7. Exact expected output/files

```
data/historical/binance/spot/BTCUSDT/1h/candles.csv    + manifest.json
data/historical/binance/spot/BTCUSDT/15m/candles.csv   + manifest.json
data/historical/binance/spot/BTCUSDT/4h/candles.csv    + manifest.json
```
Console output ends with `OVERALL: OK` (exit code 0) if every requested timeframe came back
`clean` or `minor` severity, or `OVERALL: BLOCKED` (exit code 1) otherwise — treat a `BLOCKED`
result as a genuine stop, not something to proceed past.

## 8. GO / NO-GO decision for downloading data

**GO.** The acquisition tool is verified ready, against your current source tree, by actual
execution. The one confirmed pre-training blocker (the FeatureSelector leak) is now fixed and
regression-tested with genuine before/after proof. Nothing in this session trained a model,
placed an order, or downloaded/fabricated data presented as real.

**Per your own instructions: stopping here. No training. No paper trading. Waiting for your
review before anything past data acquisition.**
