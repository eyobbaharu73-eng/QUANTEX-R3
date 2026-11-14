# QUANTEX — Pretraining Integrity Gate: Defect Fixes Changelog

Baseline: `QUANTEX_Pretraining_Fix_Package.zip` (the package the audit itself was run against).
This changelog covers the two defects the audit found, reported, and — following your
approval — fixed in this session.

## DEFECT-1 — MTF data had no forming-candle gate

**File:** `quantex_engine.py` (`DataFetcher`)

The primary timeframe's data was already protected against a still-forming last candle by
`multi_symbol.py`'s `_CandleGate`. MTF data (15m/4h context), fetched via the same module's
`fetch_mtf()`, only went through `DataValidator.validate()` — which checks candle *age exceeding
a staleness ceiling* (too old), not the opposite failure mode (too recent / still forming).

**Fix:** added `DataFetcher._drop_forming_mtf_candle()`, reproducing `_CandleGate.enforce()`'s
exact closed-candle test (same `close_buffer_sec` default, same close-time math) directly in
`quantex_engine.py` — avoiding a circular import (`multi_symbol.py` already imports
`quantex_engine.py`, not the reverse). `fetch_mtf()` now applies this to every timeframe's
dataframe before returning it. `_CandleGate` itself, and its existing primary-timeframe usage,
are completely untouched.

**Verified:** a synthetic candle opened 30 seconds ago is dropped; a candle closed 5 hours ago is
kept unchanged; a candle exactly one second short of `_CandleGate`'s own close+buffer boundary is
still correctly dropped (same boundary, not an approximation). Confirmed out of scope for
training: `MetaModel`'s source contains zero references to `mtf`.

**Scope:** live inference only. Does not affect model training in any way (MTF data has never
touched `MetaModel.train()`/`.update()` — confirmed in the audit and reconfirmed here).

## DEFECT-2 — one-row train/holdout label boundary contamination (embargo gap)

**File:** `quantex_engine.py` (`time_ordered_holdout_split`, `MetaModel.train`,
`EnsemblePredictionEngine.train`, `AdaptiveRegimeSwitcher.train_specialists`)

Every forward-labeled model class computes `tgt[i] = 1[close[i+lookahead] > close[i]]` before
splitting into train/holdout. Proven by exact index arithmetic during the audit: since row-drop
operations only ever truncate from the *end* of the dataframe, row `k` of the post-processing
arrays maps exactly to row `k` of the original data — so the *last* training row's label,
`y[n_train-1] = 1[close[n_train] > close[n_train-1]]`, uses `close[n_train]`, which is exactly
the *first holdout row's own close price*.

**Fix:** added an `embargo` parameter to `time_ordered_holdout_split()`, defaulting to `0` (any
caller that doesn't pass it explicitly gets byte-for-byte the same split as before this
parameter existed). Wired `embargo=LOOKAHEAD` into `MetaModel.train()` via a single named
constant shared with `_prep()`'s own `lookahead` argument (same discipline as the earlier
`HOLDOUT_FRAC` fix, so the two can never silently drift apart), and `embargo=1` into
`EnsemblePredictionEngine.train()` and `AdaptiveRegimeSwitcher.train_specialists()`.

**One honestly-flagged nuance:** `AdaptiveRegimeSwitcher.train_specialists()` filters rows by
regime membership *before* splitting, so row-adjacency there doesn't guarantee real-time
adjacency (there can be a time gap between consecutive regime-filtered rows). `embargo=1` still
strictly improves this site — it can only ever remove a row, never introduce a new problem — but
isn't a closed-form guarantee the way it is at the other two sites, which don't have this
filtering step. Documented directly in the code comment at that call site, not just here.

**Verified:** direct proof that without the embargo, `last_train_row + 1 == first_holdout_row`
(confirmed `True`); with `embargo=1`, that's `False`, while the holdout set's size is completely
unchanged (only the training side is trimmed, by exactly 1 row).

## Verification performed this session

- `python3 -m py_compile` on every changed file: clean.
- `tests/test_rs1_stabilization.py`: 202/202, unaffected.
- `tests/test_security_fixes.py`: 41/41 (4 new DEFECT-1 tests added).
- `tests/test_data_acquisition.py`: 12 functions / 29 checks, unaffected.
- `tests/test_feature_selection_leak.py`: 26/26 (5 new DEFECT-2 tests added).
- `stage_v_validation.py`: 23/23, 0 skipped.
- **321 total checks, all genuinely passing**, re-verified from a completely fresh zip
  extraction (see below), not just the working directory.

## What remains open (unchanged from the audit report)

- No CSV/parquet historical-data loader exists yet — confirmed out of scope for this pass,
  next-phase work.
- Class imbalance in real labels — needs checking once real data is downloaded, not before.
- The general per-model leakage/look-ahead-bias audit remains only partially repeated across
  sessions (this pass and the prior one each added targeted checks, not an exhaustive re-audit
  of all ~70 model classes).
- Live exchange connectivity has still never been tested by anyone, in any session.

## Verdict

Both approved defects are now fixed and regression-tested. Per the audit report's own
readiness gate: **A — TRAINING READY.** (Previously **C — training ready after approved
patch**; the patch is now applied and verified, so the conditional is resolved.)
