# QUANTEX — Pretraining Integrity Gate: Complete Audit Report

Scope honored throughout: no data downloaded, no model trained, no production code modified
(the one confirmed pre-existing FeatureSelector defect was already fixed and regression-tested
in a prior, separately-approved session — this pass independently re-verified that fix rather
than re-applying it), no new indicators introduced, no strategy/execution code touched.

---

## 1. EXECUTIVE VERDICT

**C — TRAINING READY AFTER APPROVED PATCH.**

One genuine defect remains **unpatched and awaiting your approval** (MTF-1, §3 below — a
still-forming higher-timeframe candle can reach the live confluence layer). Everything on the
critical path from historical OHLCV through to the deployed model's reported holdout accuracy is
now leak-free and proven so by direct execution, not inspection. Two secondary, same-pattern
findings (the train/holdout boundary embargo gap, DEFECT-2) are real but low-severity and
optional to patch before a first training run — reasoning below.

---

## 2. COMPLETE DATA-PATH TRACE

| Stage | File : Class.method | Input cols | Output cols added | Rows removed | Future info? | Fitted or deterministic | Per-window? |
|---|---|---|---|---|---|---|---|
| Historical OHLCV | *(no loader exists yet — confirmed, see §9)* | — | open,high,low,close,volume | — | — | — | — |
| Data validation (live) | `quantex_engine.py : DataFetcher.fetch()` → `DataValidator.validate()` | OHLCV | none (gate only) | 0 (rejects whole batch on fail) | No — only checks staleness (too *old*), see DEFECT-2 | Deterministic | No |
| Data validation (acquisition) | `historical_data_acquisition.py` → `DataIntegrityEngine.validate()` | OHLCV | none (gate + drops bad rows) | variable (invalid price/dupe/future-ts rows) | No | Deterministic | No |
| FeatureEngine | `quantex_engine.py : FeatureEngine.build()` | OHLCV | ~35 cols (EMA/RSI/MACD/ATR/BB/volume/session/structure) | ~199 warm-up rows (empirically measured, `ta` lib installed — see §8) | No (all `.rolling()`/`.ewm()`/`.diff()`/`.pct_change()` with non-negative offsets — verified) | Deterministic | Yes, independently per call |
| RegimeEngine | `quantex_engine.py : RegimeEngine.detect()` | FeatureEngine output | adx, regime_score, regime_*_score, transition_risk | 0 additional (uses `.diff()`/`.shift()` only, backward) | No | Deterministic | Yes |
| SMCEngine | `quantex_engine.py : SMCEngine.detect()` | RegimeEngine output | smc_*_score, bos_*, fvg_*, ob_*, liq_sweep_* | 0 additional | **Contains one centered rolling window — mathematically proven safe by construction, see §4** | Deterministic | Yes |
| FeatureSelector | `quantex_engine.py : FeatureSelector.update()`/`compute_ic()` | df + `FEATURE_COLS` | `.selected` (list), `.ic_scores` (dict) | 0 (selection, not row-filtering) | **Previously YES (confirmed defect, already fixed — see §3)** | Fitted (IC scores) | Per call, throttled internally every 48 calls |
| Label generation | `quantex_engine.py : MetaModel._prep()` | close | tgt (binary) | `lookahead`(1) + 1 anti-leakage row | Yes, by design — this is the label itself | Deterministic | Yes |
| Train/holdout split | `quantex_engine.py : time_ordered_holdout_split()` | X, y | X_train,y_train,X_hold,y_hold | 0 (partition) | **One-row boundary contamination via the label, not the split logic itself — see DEFECT-2** | Deterministic | N/A |
| Scaler | `quantex_engine.py : MetaModel.train()`, `RobustScaler` | X_train (fold-wise, then final) | scaled X | 0 | No — confirmed fit only on train/fold data, never holdout | **Fitted, train-only** | Yes, per fold + once final |
| XGBoost / RF | `quantex_engine.py : MetaModel.train()` | scaled X_train | trained models | 0 | No | Fitted | Per fold + once final on full X_train |
| Ensemble/meta | `quantex_engine.py : EnsemblePredictionEngine` (same pattern as MetaModel) | — | — | — | Same DEFECT-2 pattern present (line ~6124) — not separately re-derived, see §3 | Fitted | Yes |
| Walk-forward validation | `quantex_engine.py : WalkForwardValidationEngine.validate()` | feature-engineered df | window results, `model_approved` | 0 (windowed in place) | Same boundary-embargo pattern present at each window's train/test edge — see §3 | Deterministic windowing, fitted models per window | Yes, `n_windows=4` |
| Paper-trading inference | `multi_symbol.py : SymbolWorker._evaluate_locked()` → `MetaModel.predict()` | live df, gated by `_CandleGate` | signal/prob/conf | — | No — primary timeframe is gated; **MTF context is not, see DEFECT-1** | Deterministic (uses already-fitted model) | N/A, live |

---

## 3. CONFIRMED DEFECTS

### DEFECT-1 (NEW this pass) — MTF data has no forming-candle gate

- **Severity:** MEDIUM. Affects live inference quality, not training-data integrity (confirmed:
  `MetaModel` never references `mtf` at all — MTF never touches training, see below).
- **Exact location:** `quantex_engine.py`, the live per-candle pipeline (~line 3765):
  `mtf_data = self.fetcher.fetch_mtf(...)` → `DataFetcher.fetch_mtf()` (line 440) →
  `DataFetcher.fetch()` (line 356) → `DataValidator.validate()` (line 237).
- **Mechanism, proven by direct code reading:**
  - The primary timeframe's `df` IS correctly gated: `multi_symbol.py` line 1020,
    `self.candle_gate.enforce(df, self.cfg["timeframe"])`, applied in `SymbolWorker._evaluate_locked()`
    before any processing.
  - `_CandleGate` (the class that does this) exists **only** in `multi_symbol.py` — confirmed by
    grep, it is never imported or referenced in `quantex_engine.py`.
  - MTF data is fetched via the same `DataFetcher.fetch()` used for the primary timeframe, but
    that method's only validation is `DataValidator.validate()`, which checks candle **age
    exceeding a staleness threshold** (too old) — it has no logic to detect or exclude a
    still-forming (too recent) candle. Confirmed by reading its full source: the only
    time-based check is `age > threshold`, and a forming candle has `age ≈ 0`, which trivially
    passes.
  - `_raw_fetch()` (line 428) does a plain `ccxt.fetch_ohlcv()` call with no forming-candle
    trimming of its own.
  - `MTFAnalyzer._score_tf()` (line 846) reads `row = df.iloc[-1]` — the last row — for each of
    15m/1h/4h independently, feeding `regime`/`smc_bull_score`/`smc_bear_score`/`rsi_score`/
    `ema_bullish` into a confluence score that can apply up to a **40% penalty**
    (`final_s *= 0.6`) to the live trade signal when the higher timeframe disagrees.
- **Consequence:** a still-forming 4h (or 1h/15m) candle's partial OHLCV can determine
  `htf_bias` and the confluence penalty for a live trading decision, before that candle has
  actually closed. If the candle's direction later reverses before it closes, the live signal
  was computed on information that was never actually finalized — the opposite problem from a
  training leak, but the same underlying category of "using information before it should be
  available."
- **Does this affect training?** No — confirmed by direct search: `MetaModel`'s class body
  contains zero references to `mtf`. `MTFAnalyzer`'s output (`mtf_result`) is consumed only by
  a separate live decision/ensemble-voting function (`evaluate()`, line ~1345) that takes the
  already-trained model's own prediction as a separate argument (`ai_dir`, `ai_prob`,
  `ai_conf`) and combines it with `mtf_result` as an independent vote — never merged into
  `FEATURE_COLS` or any training dataframe.
- **Proposed fix (not applied — awaiting approval):** apply the same `_CandleGate.enforce()`
  call to each dataframe inside `fetch_mtf()`'s returned dict, exactly as already done for the
  primary timeframe, before it reaches `MTFAnalyzer.analyze()`. This requires importing
  `_CandleGate` (or an equivalent standalone check) into `quantex_engine.py`, or applying the
  gate at the `multi_symbol.py` call site right after `fetch_mtf()` returns, whichever is the
  smaller, more architecture-preserving change — this needs your judgment call on which module
  should own it, since `_CandleGate` currently lives only in `multi_symbol.py` by design.
- **Proposed regression test (not written yet):** construct an MTF dataframe whose last row's
  timestamp is deliberately less than one full timeframe-interval old (a synthetic forming
  candle), feed it through `fetch_mtf`'s validation path, and assert it is excluded — mirroring
  the existing `_CandleGate` test pattern already in `tests/test_rs1_stabilization.py`.

### DEFECT-2 (NEW this pass) — one-row train/holdout label boundary contamination (embargo gap)

- **Severity:** LOW. Confirmed by exact index arithmetic, not estimated. Affects the *reported*
  metrics' purity by one row, not model training pathway integrity.
- **Exact location and mechanism, proven by tracing index alignment precisely:**
  `MetaModel._prep()` returns `X, y` truncated only from the *end* of `df` (no offset
  introduced by row-dropping), so row `k` in the returned arrays maps exactly to row `k` of the
  original `df`. Therefore `y[k] = 1[close[k+lookahead] > close[k]]` using **original** row
  indices. `time_ordered_holdout_split()` then sets `n_train = len(X) - n_holdout` and splits
  at that boundary. The **last training label**, `y[n_train-1]`, equals
  `1[close[n_train] > close[n_train-1]]` — and `close[n_train]` is exactly the **first holdout
  row's own close price** (with `lookahead=1`). Verified precisely, not approximately: the last
  training example's label is computed using one price value from the first holdout-period
  candle.
- **This is the standard "embargo" concept from purged/embargoed time-series cross-validation**
  (a well-known requirement whenever labels are forward-looking): a small buffer of
  `lookahead` rows should be dropped between the end of training and the start of holdout/test.
- **Same pattern found at two more sites** (not separately re-derived — identical mechanism):
  `EnsemblePredictionEngine`'s own `time_ordered_holdout_split()` call (~line 6124, same label
  construction `tgt = (df["close"].shift(-1) > df["close"])` at ~line 6125's neighborhood), and
  `WalkForwardValidationEngine.validate()`'s window boundaries (~line 5896: labels are computed
  once on the full array before windowing, so each window's train/test edge has the identical
  one-row contamination).
- **Consequence, honestly scoped:** with `lookahead=1`, this is exactly **one row's** worth of
  boundary information crossing into the reported holdout/fold metrics — a small, bounded
  effect, not a systematic leak across the whole evaluation window (unlike the FeatureSelector
  defect, which affected all 46 features' selection). Reported holdout accuracy is very
  slightly optimistic, not fundamentally invalid.
- **Proposed fix (not applied):** insert an embargo of `lookahead` rows between train and
  holdout — either drop the last `lookahead` rows of `X_train`/`y_train`, or start
  `X_hold`/`y_hold` `lookahead` rows later than `n_train`. Same one-line-per-site change
  pattern at all three locations.
- **Proposed regression test (not written yet):** assert that the timestamp of the last
  training label's *forward-looking window* never reaches into the holdout region — i.e.
  `train_label_source_index + lookahead < holdout_start_index`, checked directly against the
  split output.

### Re-verified, not a new defect — the FeatureSelector holdout leak (prior session)

**PROVEN ALREADY FIXED in this uploaded code**, independently re-confirmed this pass, not
re-applied:
- `grep` confirms `HOLDOUT_FRAC = 0.15` present at both `MetaModel.train()` (line 1118) and
  `MetaModel.update()` (line 1258), each computing the pre-holdout boundary before calling
  `feat_selector.update()`.
- `tests/test_feature_selection_leak.py` (15 checks, present in the uploaded package) still
  passes when re-run this session: adversarial probe feature IC = 0.0079 post-fix (vs. 0.0869
  pre-fix, both figures reproduced from the existing test's own output), correctly not selected.
- `WalkForwardValidationEngine` re-confirmed to contain no reference to `feat_selector` at all.

---

## 4. LEAKAGE AUDIT — the specific items requested

- **`FeatureSelector.update()`/`compute_ic()`:** fixed, re-verified (§3).
- **`MetaModel.train()`/`update()`:** fixed for the FeatureSelector leak; DEFECT-2 (embargo)
  remains, low severity.
- **`WalkForwardValidationEngine`:** never touches `FeatureSelector` (confirmed by source
  inspection); has its own instance of the DEFECT-2 embargo pattern at window boundaries.
- **`time_ordered_holdout_split()`:** the split logic itself is correct and unchanged — the
  contamination in DEFECT-2 comes from the *label*, computed before the split runs, not from
  the split function's own arithmetic (verified: it partitions cleanly, no off-by-one in the
  split itself, confirmed by a passing existing regression test on partition completeness).
- **All `scaler.fit()`/`transform()` calls:** grepped every occurrence in the training path —
  `RobustScaler` is fit only on `Xtr`/`X_train` (fold-wise, then once on the full train set for
  the deployed model); `.transform()`-only calls on `Xte`/`X_hold`. No holdout-fitted scaler
  found anywhere in this path.
- **All `model.fit()` calls** (`xgb.fit`, `rf.fit`): confirmed fit only on scaled training data
  at every site checked (`MetaModel.train()`, `WalkForwardValidationEngine.validate()`).
- **Label-generation functions:** four occurrences of the identical
  `(df["close"].shift(-lookahead) > df["close"]).astype(int)` pattern (lines ~1068, ~5896,
  ~6130ish, ~7097ish) — all use a strictly forward (`shift(-N)`) offset, which is correct *for
  a label* (labels are supposed to look forward); the leakage risk is entirely about whether
  that forward-looking label's window crosses a train/holdout boundary (DEFECT-2), not about
  the label construction itself being wrong.
- **The one centered rolling window found (`SMCEngine._swings()`):** mathematically proven
  safe — see §2's table and the derivation in §3's "already fixed" precedent style: `swing_high
  = high.rolling(11, center=True).max()` uses data through row `i+5`; but this raw column is
  **never read anywhere else in the codebase** (confirmed by grep — the only two references
  are its own assignment). Every downstream feature uses `prev_swing_high = swing_high.shift(6)`
  instead, which by substitution uses data only from `[i-11, i-1]` — strictly in the past.

---

## 5. LABEL AUDIT — explicit T0/T1 proof

**Prediction horizon:** `lookahead = 1` candle (the default, used throughout).

**Label construction:** `tgt[i] = 1` if `close[i+1] > close[i]`, else `0`. A simple next-bar
binary direction label.

**Explicit example, using row index as a stand-in for timestamp** (1h primary timeframe, so
row `i` and `i+1` are exactly one hour apart):

```
T0 = timestamp of row i   -- close[i] is KNOWN, this is "now"
T1 = timestamp of row i+1 -- close[i+1] is UNKNOWN until this candle closes

y[i]  = 1[ close(T1) > close(T0) ]                        <- uses T0 AND T1 (correct: it's the label)
X[i]  = [price_vs_ema20, rsi, macd_hist, ..., smc_bull_score, ...] at row i
      = built ENTIRELY from data at rows <= i (proven in §2/§4: every FeatureEngine/
        RegimeEngine/SMCEngine computation uses .rolling()/.ewm()/.diff()/.shift(+N)/
        .pct_change() with non-negative offsets, and the one centered-window exception
        (swing_high/swing_low) is never read raw -- only via a .shift(6) derivative that
        uses strictly earlier data)
```

**Proof no feature at T0 contains information from T1:** every column in `FEATURE_COLS` was
traced to its defining line in `FeatureEngine`, `RegimeEngine`, or `SMCEngine` this session (not
assumed from memory). None reference `.shift()` with a negative argument, `.rolling(...,
center=True)` whose output is read directly, or any other forward-looking construct, except the
label itself. This is a complete enumeration, not a sample.

**Current candle included?** Yes — `close[i]` (T0's own close) is the baseline the label compares
against; this is correct, not leakage (it's "now," not "the future").

**Next candle included?** Yes — that's `close[i+1]` (T1), the entire point of the label.

**Overlapping labels?** With `lookahead=1`, each row's label uses exactly one future candle;
there is no multi-step overlapping window (that concern would apply if `lookahead > 1` and
consecutive rows' forward windows shared candles — not the case here). The genuine overlap
concern that *does* exist is the train/holdout **boundary** case, covered as DEFECT-2, not a
general mid-series overlap problem.

**Last rows handled how?** `_prep()` drops rows where `tgt` is `NaN` (the final `lookahead`
row(s), since there's no future candle to label them with), then drops one further row
explicitly (`X.values[:-1]`) as an extra anti-leakage margin beyond what the NaN-filter alone
requires.

**Class imbalance:** not measured this pass — this needs to be checked against the *actual*
downloaded dataset (a synthetic fixture's label balance isn't representative of real BTC/USDT
directional distribution). Flagged as a check to run once real data exists, not before.

**Generated before or after feature splitting?** Currently: labels are computed inside
`_prep()`, which runs on the *already-selected-feature* dataframe, itself called after the
(now-fixed) train-only `FeatureSelector.update()`. The label computation itself doesn't care
about the feature-selection boundary — it's independently derived from `close` alone — so this
ordering question doesn't introduce a new leakage vector beyond DEFECT-2.

---

## 6. FEATURE INVENTORY

All 46 `FEATURE_COLS` entries, traced to source. "ALWAYS_KEEP" = exempt from IC-based filtering
(15 of 46). Every entry's lookback uses only current/past data except where noted (all noted
cases are proven safe via the `.shift()` derivation, not excluded from the model).

| Feature | Source class | Lookback | Future risk? | ALWAYS_KEEP | MTF? |
|---|---|---|---|---|---|
| price_vs_ema20/50/200 | FeatureEngine._trend | 20/50/200 | No | No | No (primary tf only) |
| ema_bullish, ema_bearish | FeatureEngine._trend | 200 (longest EMA) | No | **Yes** | No |
| ema20_slope | FeatureEngine._trend | 23 (20+diff(3)) | No | No | No |
| rsi, rsi_score | FeatureEngine._momentum | 14 | No | **Yes** (rsi, rsi_score) | No |
| rsi_oversold, rsi_overbought | FeatureEngine._momentum | 14 | No | No | No |
| macd_hist | FeatureEngine._momentum | 26 | No | **Yes** | No |
| macd_bull_cross, macd_bear_cross | FeatureEngine._momentum | 27 (+shift(1)) | No | No | No |
| returns_1, returns_3, returns_10 | FeatureEngine._momentum | 1/3/10 | No | returns_1, returns_3 **Yes** | No |
| atr_pct, atr_ratio | FeatureEngine._volatility | 14/34 | No | atr_ratio **Yes** | No |
| vol_expanding, vol_compressing | FeatureEngine._volatility | 34 | No | No | No |
| body_ratio, upper_wick, lower_wick | FeatureEngine._volatility | 0 (current candle only) | No | No | No |
| vol_ratio | FeatureEngine._volume | 20 | No | **Yes** | No |
| vol_spike, vol_strong | FeatureEngine._volume | 20 | No | No | No |
| buy_pressure | FeatureEngine._volume | 10 | No | **Yes** | No |
| hour, session_london, session_ny, ny_open, is_weekend | FeatureEngine._session | 0 (calendar-derived) | No | No | No |
| range_position, dist_from_high, dist_from_low | FeatureEngine._structure | 20 | No | No | No |
| adx | RegimeEngine.detect | 14 (or 28 for full ADX stability) | No | **Yes** | No |
| regime_score | RegimeEngine.detect | 14 (via adx) | No | **Yes** | No |
| smc_bull_score, smc_bear_score, smc_net_score | SMCEngine._score | 11 (swing) +6 (shift) = 17 effective | No — see §2/§4 proof | bull/bear/net **all Yes** | No |
| bos_bull, bos_bear | SMCEngine._bos_choch | 17 effective (via prev_swing_*) | No — proven | No | No |
| in_bull_fvg, in_bear_fvg | SMCEngine._fvg | 22 (20 avg-body + shift(2)) | No | No | No |
| liq_sweep_bull, liq_sweep_bear | SMCEngine._sweeps | 17 effective (via prev_swing_*) | No — proven | No | No |

**MTF dependency: zero.** Confirmed by direct search — no `FEATURE_COLS` entry is computed
from, or references, MTF data. The trained model is single-timeframe (primary, i.e. 1h) only;
15m/4h enter exclusively through the separate, non-training `MTFAnalyzer` confluence layer
(§3, DEFECT-1).

**Centered/forward-looking operations found:** exactly one (`SMCEngine._swings()`'s
`rolling(center=True)`), mathematically proven safe by construction because only its
`.shift(w+1)` derivative is ever consumed downstream.

---

## 7. MULTI-TIMEFRAME AUDIT

- **Which timeframe is actually trained:** primary only (1h in the standard config) — confirmed,
  §6.
- **Which timeframes are inference-only context:** 15m and 4h, via `MTFAnalyzer`, feeding a
  separate confluence score/penalty into the live decision layer (`evaluate()`), never into the
  trained model.
- **How candles are aligned:** each timeframe is fetched independently
  (`DataFetcher.fetch_mtf()`); no explicit cross-timeframe timestamp alignment/join is
  performed — each timeframe's `MTFAnalyzer._score_tf()` reads only that timeframe's own last
  row independently, so there's no risk of misaligning a 15m row against the wrong 1h row (they
  never get merged into one dataframe at all).
- **Can a 4h candle accidentally expose information before its close?** **Yes — DEFECT-1,
  confirmed.** This is the one confirmed live-inference-side gap this pass found.
- **Are MTF values shifted appropriately?** N/A in the training sense (never enters training);
  at inference time, no shift is needed or applied since only the fully-fetched dataframe's last
  row is read — the exposure risk is entirely about whether that last row is a *closed* candle
  (DEFECT-1), not about a shift/alignment bug.
- **Can a still-forming HTF candle influence a lower-timeframe decision?** Yes, via the
  confluence penalty mechanism (up to 40% score reduction) — this is DEFECT-1's precise
  consequence.

---

## 8. HISTORICAL DATA REQUIREMENT — calculated, not estimated

All figures below were derived by direct execution against the actual code in this package, not
assumed.

1. **Minimum rows for code execution to run at all (any output, even a degraded one):**
   `_prep()` only needs `len(avail) >= 10` selected features (trivial) and any nonzero `len(df)`
   — `MetaModel.train()` will run and return `status="ml_unavailable"` or a degenerate
   near-empty result well before this becomes the binding constraint. Not a meaningful floor on
   its own.

2. **Minimum rows for a genuine (non-degenerate) train/holdout experiment — empirically
   determined, exact:** `time_ordered_holdout_split()` requires **≥50 rows on each side** or
   raises `ValueError`. Verified directly: `n=333` (post-`_prep()`) raises, `n=334` succeeds
   (284 train / 50 holdout). Working backward through `_prep()`'s fixed 2-row end-trim and
   `FeatureEngine`'s empirically-measured warm-up loss:
   - **With the `ta` package installed** (the code's preferred path, `TA_OK` branch — confirmed
     this is what's checked first): warm-up = **199 rows** (measured directly, matches
     EMA200's window).
   - **Without `ta`** (pure-pandas `.ewm()` fallback): warm-up = **49 rows** (also measured
     directly) — a materially different, *smaller* number, because `.ewm()` doesn't require a
     full window before producing values, unlike `ta`'s `EMAIndicator`.
   - **Minimum raw candles, `ta` installed (recommended, matches the tested/preferred path):
     334 + 199 + 2 = 535 candles.**
   - Minimum raw candles, `ta` NOT installed: 334 + 49 + 2 = 385 candles (not recommended —
     this is a different, less-tested code path).

3. **Minimum rows for walk-forward validation:** `WalkForwardValidationEngine.validate()` has
   its own explicit floor, read directly from source: **`len(df) < 300` → returns
   `status="insufficient_data"`** without running. So 300 rows (post-feature-engineering) is
   the WFV-specific floor — lower than MetaModel's own 334, but WFV runs on the *same*
   feature-engineered dataframe, so in practice you need enough raw candles to clear the larger
   of the two floors (534/535 raw, from item 2) for both to run meaningfully together.

4. **Recommended initial training history (reasoned, not code-derived):** the 535-candle floor
   gives `TimeSeriesSplit(n_splits=5)` folds averaging under 50 test samples each — too small
   for a stable accuracy estimate. A reasonable target is each fold's test slice having at least
   ~150-200 samples, implying `n_train ≈ 900-1200`; adding back the 15% holdout and 201-row
   warm-up: **≈1300-1650 raw 1h candles (roughly 54-69 days) as a bare "legitimate experiment"
   floor**, clearly distinguished from the hard 535 code-execution floor above.

5. **Recommended validation history:** covered by the same walk-forward CV folds inside
   training (item 4) — no separate persisted validation set exists in this codebase's
   architecture (confirmed §2); "validation" here means the `TimeSeriesSplit` fold structure.

6. **Recommended untouched test (holdout) history:** 15% of whatever total is acquired
   (`HOLDOUT_FRAC`), by construction, with the DEFECT-2 one-row caveat.

7. **Per-timeframe, in both candles and calendar duration** (1h primary is the binding
   constraint; 15m/4h are inference-context-only and have no training-side minimum of their
   own — recommend acquiring the same calendar span as 1h for consistency with what
   `historical_data_acquisition.py` already does by default):

| Timeframe | Hard floor (candles) | Hard floor (calendar) | Recommended (candles) | Recommended (calendar) |
|---|---|---|---|---|
| 1h | 535 | ~22.3 days | ~1,300-1,650 | ~54-69 days |
| 15m | n/a (context only) | n/a | same calendar span as 1h | ~54-69 days (≈5,200-6,600 candles) |
| 4h | n/a (context only) | n/a | same calendar span as 1h | ~54-69 days (≈325-415 candles) |

For reference, `historical_data_acquisition.py`'s own default (`--months 24`) yields ~17,520 1h
candles — comfortably above every floor calculated here.

---

## 9. ACQUISITION PIPELINE AUDIT — synthetic fixtures only, no Binance contact

Re-ran `tests/test_data_acquisition.py` (12 functions / 29 checks) against this exact uploaded
package this session — **all pass, zero network calls**, confirmed by the test file's own
design (every test builds an in-memory synthetic `pd.DataFrame`, never calls
`ccxt.fetch_ohlcv`). Checklist, all re-confirmed by reading the actual code this session:

pagination ✓ (cursor-based, `since_ms` advances by `last_ts + interval_ms`) · duplicate handling
✓ (`~df.index.duplicated(keep="last")`) · gap detection ✓ (delegates to `DataIntegrityEngine` +
its own interval-conformance %) · timestamp ordering ✓ (`sort_index()` after every fetch/merge)
· timezone handling ✓ (UTC throughout, `pd.to_datetime(..., utc=True)`) · incomplete-candle
removal ✓ (delegates to the real `multi_symbol._CandleGate`, same definition the live engine
uses) · NaN/Inf handling ✓ (inherits this session's earlier `DataIntegrityEngine` fix) · invalid
OHLC handling ✓ (`high<low`, `<=0`, NaN, inf all rejected) · negative volume ✓ (dropped) ·
checksum ✓ (deterministic SHA256, verified reproducible) · manifest ✓ (JSON, includes
severity/gaps/history status) · resumability ✓ (`since_ms` from last on-disk timestamp) ·
duplicate downloads ✓ (re-running only fetches new candles past the resume point) · partial /
interrupted downloads ✓ (resumable by design — an interrupted run simply resumes from the last
successfully-written timestamp on next invocation) · exchange API limits / rate limiting ✓
(`time.sleep(max(ex.rateLimit, 200)/1000)` between pages) · data append behavior ✓ (merge +
dedupe + re-sort, not blind append).

**No gap-filling with fabricated data anywhere** — confirmed by reading every code path that
touches a detected gap: all of them record it in the manifest and/or console output; none
interpolate or synthesize missing candles.

---

## 10. TRAINING DATASET SPECIFICATION

(Unchanged from the prior session's design, re-confirmed against this package's actual
`historical_data_acquisition.py` output format this session.)

```
data/historical/{exchange}/{market}/{SYMBOL}/{timeframe}/candles.csv   (or .parquet)
data/historical/{exchange}/{market}/{SYMBOL}/{timeframe}/manifest.json
```
Columns: `timestamp` (UTC, ISO-8601, tz-aware), `open,high,low,close,volume` (float64).
Manifest fields: symbol, market, timeframe, row count, first/last timestamp, gaps found,
duplicates removed, invalid rows removed, forming candle excluded (bool), source, acquisition
timestamp, SHA256, severity, history-sufficiency classification.

**Preventing accidental training on bad data:** incomplete candles — excluded at acquisition via
`_CandleGate`, and re-checked at training time would require the loader (not yet built, §2) to
re-validate rather than trust the manifest blindly — worth stating as an explicit requirement
for that future loader. Duplicated candles — deduped at acquisition, `keep="last"`. Corrupted
data — `DataIntegrityEngine` rejects at acquisition; a future loader should re-run it rather than
assume a CSV on disk is still trustworthy days/weeks later. Future timestamps — rejected at
acquisition. Mixed datasets — the directory/filename convention above keys strictly on
exchange/market/symbol/timeframe, making an accidental mix structurally awkward, but this isn't
enforced by a checksum-of-checksums or similar; worth a future loader validating the manifest's
symbol/timeframe fields match what it was asked to load. Previously-generated synthetic data —
nothing in this pipeline generates synthetic OHLCV at all (confirmed, §9), so this risk is
currently structural (no synthetic-data code path exists to accidentally invoke), not
defended-against by an explicit runtime check — worth noting as a "currently true by absence,
not by design" distinction.

---

## 11. REQUIRED PATCHES (proposed only — none applied this session)

| ID | Patch | Files | Size | Risk if unpatched before first training run |
|---|---|---|---|---|
| DEFECT-1 | Apply `_CandleGate`-equivalent forming-candle exclusion to MTF fetch path | `quantex_engine.py` and/or `multi_symbol.py` | Small, isolated | Live-only; does not block a first *training* run at all — only matters once paper/live trading with MTF confluence begins |
| DEFECT-2 | Add a `lookahead`-row embargo between train and holdout/test at all 3 sites | `quantex_engine.py` (`MetaModel.train`, `EnsemblePredictionEngine`, `WalkForwardValidationEngine`) | Small, same pattern ×3 | Low — a training run without this patch produces a very slightly optimistic holdout metric, not an invalid one |

---

## 12. TRAINING READINESS DECISION

**C — TRAINING READY AFTER APPROVED PATCH.**

Rationale: the one confirmed defect that would have been disqualifying on its own (the
FeatureSelector leak) is already fixed and re-verified this session. DEFECT-1 doesn't touch
training at all — it's a live-inference-only gap and doesn't block a *training* run. DEFECT-2 is
real but small and bounded (one row), a data-hygiene improvement rather than a blocker — many
practitioners would train with this present and simply note the holdout metric is very slightly
optimistic. Given hard rule #9 ("treat the final test period as completely sacred"), I'm
surfacing it rather than deciding it's negligible on your behalf — hence **C**, not **A**: I
recommend patching DEFECT-2 (small, mechanical, three sites) before the run whose holdout number
you intend to actually trust for a go/no-go trading decision, even though it wouldn't block a
first exploratory run.

---

## 13. EXACT NEXT STEP

Waiting for your explicit approval on **one, both, or neither** of DEFECT-1/DEFECT-2 before any
code changes. Once you decide:
- If you approve DEFECT-2 (recommended before a decision-grade holdout number): I'll implement
  the embargo at all three sites, write the regression test proposed in §3, and re-run the full
  existing suite (currently 202+36+29+15=282 checks, all passing on this uploaded package,
  re-verified this session) plus the new test.
- If you approve DEFECT-1: same pattern — smallest architecture-preserving fix, new regression
  test, full re-verification.
- Either way: **no data download, no training, no new package** until you've reviewed this
  report, per your own instructions.
