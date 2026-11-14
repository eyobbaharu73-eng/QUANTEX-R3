"""
test_feature_selection_leak.py
======================================================================
Regression tests for the FeatureSelector chronological holdout leak,
confirmed and fixed in the data-acquisition/pre-training remediation
pass:

  MetaModel.train() and MetaModel.update() both called
  self.feat_selector.update(df, FEATURE_COLS) using the FULL, unsplit
  df -- before the chronological holdout split carved off the final
  15%. FeatureSelector.compute_ic() computes each feature's Spearman
  correlation against forward returns over whatever df it's handed, so
  the set of features the model is even allowed to use was chosen
  partly using correlation statistics from the window later reported
  as "never touched during training." Fixed by determining the
  train/holdout boundary FIRST and giving FeatureSelector only the
  pre-holdout slice, in both call sites, using one shared HOLDOUT_FRAC
  constant so the pre-computed boundary and the real X/y split can
  never drift apart.

Run after any future change to MetaModel.train()/update()/_prep(),
FeatureSelector.compute_ic()/update(), or time_ordered_holdout_split()
in quantex_engine.py.

Usage: python tests/test_feature_selection_leak.py
Exits 0 on full pass, 1 on any failure.
"""
import sys, os, shutil, tempfile
import numpy as np
import pandas as pd

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_THIS_DIR)
sys.path.insert(0, _PROJECT_ROOT)

FAILURES = []
def check(name, cond):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {name}")
    if not cond:
        FAILURES.append(name)


PROBE_COL = "dist_from_high"  # real FEATURE_COLS member, not in ALWAYS_KEEP


def _build_adversarial_df(n=800, seed=12):
    """A fake-signal probe with ~0 correlation to the forward label in
    the first 85% of rows, but strong deterministic correlation ONLY
    in the final 15% (the chronological holdout window)."""
    import quantex_engine as qe
    rng = np.random.default_rng(seed)
    close = 60000 + np.cumsum(rng.normal(0, 50, n))
    df = pd.DataFrame(index=pd.date_range("2024-01-01", periods=n, freq="1h", tz="UTC"))
    df["close"] = close
    df["open"] = close + rng.normal(0, 5, n)
    df["high"] = df[["open", "close"]].max(axis=1) + abs(rng.normal(5, 3, n))
    df["low"]  = df[["open", "close"]].min(axis=1) - abs(rng.normal(5, 3, n))
    df["volume"] = abs(rng.normal(100, 20, n))
    for col in qe.FEATURE_COLS:
        df[col] = rng.normal(0, 1, n)

    fwd_return = df["close"].pct_change(1).shift(-1)
    n_holdout = max(1, int(n * 0.15))
    boundary = n - n_holdout
    probe = rng.normal(0, 1, n)
    probe[boundary:] = (fwd_return.values[boundary:] * 500) + rng.normal(0, 0.01, n - boundary)
    df[PROBE_COL] = probe
    return df, boundary


def _build_genuinely_predictive_df(n=800, seed=7, probe_col="rsi_oversold"):
    """A feature with real, consistent predictive power across the
    ENTIRE dataset (train AND holdout alike) -- the fix must not
    collateral-damage a feature that's legitimately informative on the
    training window alone."""
    import quantex_engine as qe
    rng = np.random.default_rng(seed)
    close = 60000 + np.cumsum(rng.normal(0, 50, n))
    df = pd.DataFrame(index=pd.date_range("2024-01-01", periods=n, freq="1h", tz="UTC"))
    df["close"] = close
    df["open"] = close + rng.normal(0, 5, n)
    df["high"] = df[["open", "close"]].max(axis=1) + abs(rng.normal(5, 3, n))
    df["low"]  = df[["open", "close"]].min(axis=1) - abs(rng.normal(5, 3, n))
    df["volume"] = abs(rng.normal(100, 20, n))
    for col in qe.FEATURE_COLS:
        df[col] = rng.normal(0, 1, n)

    fwd_return = df["close"].pct_change(1).shift(-1)
    # Consistently correlated with the forward return across the WHOLE
    # series (not just one window) -- a real signal, not a leak artifact.
    genuine = (fwd_return.fillna(0).values * 800) + rng.normal(0, 0.3, n)
    df[probe_col] = genuine
    return df


def _fresh_model_dir():
    d = tempfile.mkdtemp()
    return d


def test_adversarial_leaked_feature_not_selected():
    """The core fix, directly proven: a feature with zero real
    predictive power on the training window, but strong correlation
    confined to the holdout window, must NOT be selected."""
    import quantex_engine as qe
    if not (qe.XGB_OK and qe.SKLEARN_OK):
        print("[SKIP] xgboost/sklearn not available in this environment "
             "-- cannot exercise the full MetaModel.train() path")
        return
    df, boundary = _build_adversarial_df()

    # Sanity check on the fixture itself: genuinely near-zero on the
    # training window alone, genuinely large on the full (leaked) window.
    fwd = df["close"].pct_change(1).shift(-1)
    train_only_ic = abs(df[PROBE_COL].iloc[:boundary].corr(fwd.iloc[:boundary], method="spearman"))
    full_ic = abs(df[PROBE_COL].corr(fwd, method="spearman"))
    check("fixture sanity: train-only IC is genuinely below the 0.02 selection threshold",
          train_only_ic < 0.02)
    check("fixture sanity: full-df IC (what the OLD buggy code would compute) is well above threshold",
          full_ic > 0.02)

    mm = qe.MetaModel(model_dir=_fresh_model_dir())
    stats = mm.train(df)
    check("train() completes successfully against the adversarial fixture",
          stats.get("status") == "complete")
    check("adversarial probe feature is NOT selected "
         "(no holdout-window leakage into feature selection)",
         PROBE_COL not in mm.feat_selector.selected)
    ic_seen = mm.feat_selector.ic_scores.get(PROBE_COL)
    check("FeatureSelector's own recorded IC for the probe matches the "
         "train-only signal, not the leaked full-df signal",
         ic_seen is not None and abs(ic_seen) < 0.02)


def test_genuinely_predictive_feature_still_selected():
    """The fix must not be a blunt instrument: a feature with real,
    consistent predictive power on the training window alone must
    still survive selection."""
    import quantex_engine as qe
    if not (qe.XGB_OK and qe.SKLEARN_OK):
        print("[SKIP] xgboost/sklearn not available in this environment")
        return
    probe_col = "rsi_oversold"
    df = _build_genuinely_predictive_df(probe_col=probe_col)
    mm = qe.MetaModel(model_dir=_fresh_model_dir())
    stats = mm.train(df)
    check("train() completes successfully against the genuine-signal fixture",
          stats.get("status") == "complete")
    check("a genuinely predictive feature (real signal within the "
         "training window itself) is still selected after the fix",
         probe_col in mm.feat_selector.selected)


def test_chronological_split_unchanged():
    """The fix must not alter time_ordered_holdout_split's own
    behavior or boundary math -- only what FeatureSelector is shown
    beforehand."""
    import quantex_engine as qe
    X = np.arange(1000).reshape(-1, 1).astype(float)
    y = (np.arange(1000) % 2)
    X_train, y_train, X_hold, y_hold = qe.time_ordered_holdout_split(X, y, holdout_frac=0.15)
    check("holdout is exactly the final 15% by row count",
          len(X_hold) == int(1000 * 0.15))
    check("train is exactly the complementary prefix",
          len(X_train) == 1000 - int(1000 * 0.15))
    check("holdout rows are strictly the chronologically LAST rows",
          X_hold[0][0] == X_train[-1][0] + 1)
    check("train/holdout split is a clean partition with no overlap or gap",
          len(X_train) + len(X_hold) == 1000)


def test_scaler_still_fitted_train_only():
    """Confirms the fix didn't accidentally touch the (already-correct,
    per the original independent review) scaler-fitting behavior --
    the scaler must still never see holdout rows."""
    import quantex_engine as qe
    if not (qe.XGB_OK and qe.SKLEARN_OK):
        print("[SKIP] xgboost/sklearn not available in this environment")
        return
    df, boundary = _build_adversarial_df(n=800, seed=99)
    mm = qe.MetaModel(model_dir=_fresh_model_dir())
    mm.train(df)
    check("scaler was fitted (training completed and produced a scaler)",
          mm.scaler is not None)
    # RobustScaler exposes center_/scale_ only after fit(); their
    # presence with the correct feature-count confirms a real fit
    # happened, not a skipped/degenerate path.
    check("fitted scaler's feature count matches the selected feature count",
          hasattr(mm.scaler, "center_")
          and len(mm.scaler.center_) == len(mm.feat_selector.selected))


def test_walk_forward_validation_engine_unaffected():
    """Confirms the scoping claim directly: WalkForwardValidationEngine
    does not go through FeatureSelector at all, so it was never
    affected by this leak and this fix doesn't touch it."""
    import quantex_engine as qe
    import inspect
    src = inspect.getsource(qe.WalkForwardValidationEngine)
    check("WalkForwardValidationEngine's source contains no reference "
         "to feat_selector or FeatureSelector",
         "feat_selector" not in src and "FeatureSelector" not in src)


def test_holdout_frac_constant_cannot_drift():
    """Confirms the two HOLDOUT_FRAC usages inside MetaModel.train()
    (the pre-computed FeatureSelector boundary, and the real
    time_ordered_holdout_split call) are the same local variable, not
    two independently-hardcoded 0.15 literals that could silently
    diverge in a future edit."""
    import quantex_engine as qe
    import inspect
    src = inspect.getsource(qe.MetaModel.train)
    check("train() defines HOLDOUT_FRAC as a single named constant",
          "HOLDOUT_FRAC = 0.15" in src)
    check("both usages reference the named constant, not a second "
         "hardcoded 0.15 literal",
         src.count("holdout_frac=0.15") == 0
         and "holdout_frac=HOLDOUT_FRAC" in src)


# ── DEFECT-2 (pretraining integrity gate audit): train/holdout label
# boundary embargo ────────────────────────────────────────────────────

def test_defect2_no_embargo_shows_the_original_contamination():
    """Documents the defect precisely (not just the fix): without an
    embargo, the last training row's forward label reaches exactly
    into the first holdout row -- proven by index arithmetic, not
    estimated."""
    import quantex_engine as qe
    n = 1000
    X = np.arange(n).reshape(-1, 1).astype(float)
    y = (np.arange(n) % 2)
    X_tr, y_tr, X_ho, y_ho = qe.time_ordered_holdout_split(X, y, holdout_frac=0.15)
    last_train_idx = int(X_tr[-1][0])
    first_holdout_idx = int(X_ho[0][0])
    check("fixture sanity: without embargo, last train row's forward "
         "label would use the first holdout row's own close",
         last_train_idx + 1 == first_holdout_idx)


def test_defect2_embargo_closes_the_boundary_gap():
    """The fix, directly proven: with embargo=1 (matching lookahead=1),
    the last training row's forward label no longer reaches into the
    holdout, while the holdout itself stays exactly the same size."""
    import quantex_engine as qe
    n = 1000
    X = np.arange(n).reshape(-1, 1).astype(float)
    y = (np.arange(n) % 2)
    X_tr_before, _, X_ho_before, _ = qe.time_ordered_holdout_split(X, y, holdout_frac=0.15)
    X_tr, y_tr, X_ho, y_ho = qe.time_ordered_holdout_split(X, y, holdout_frac=0.15, embargo=1)
    last_train_idx = int(X_tr[-1][0])
    first_holdout_idx = int(X_ho[0][0])
    check("with embargo=1, the last training row's forward label no "
         "longer reaches the first holdout row",
         last_train_idx + 1 != first_holdout_idx)
    check("holdout set is exactly the same size as without the embargo "
         "(the embargo only trims the training side)",
         len(X_ho) == len(X_ho_before))
    check("training set is exactly 1 row smaller than without the embargo",
         len(X_tr_before) - len(X_tr) == 1)


def test_defect2_embargo_defaults_to_zero_backward_compatible():
    """Any caller that doesn't pass embargo explicitly must get
    byte-for-byte the same split as before this parameter existed."""
    import quantex_engine as qe
    n = 1000
    X = np.arange(n).reshape(-1, 1).astype(float)
    y = (np.arange(n) % 2)
    X_tr_a, y_tr_a, X_ho_a, y_ho_a = qe.time_ordered_holdout_split(X, y, holdout_frac=0.15)
    X_tr_b, y_tr_b, X_ho_b, y_ho_b = qe.time_ordered_holdout_split(X, y, holdout_frac=0.15, embargo=0)
    check("embargo=0 (or omitted) is byte-for-byte identical to the "
         "pre-fix behavior",
         np.array_equal(X_tr_a, X_tr_b) and np.array_equal(X_ho_a, X_ho_b))


def test_defect2_applied_at_metamodel_train_site():
    """Confirms the fix is actually wired into MetaModel.train(), not
    just available as an unused function parameter."""
    import quantex_engine as qe
    import inspect
    src = inspect.getsource(qe.MetaModel.train)
    check("MetaModel.train() defines a named LOOKAHEAD constant",
          "LOOKAHEAD = 1" in src)
    check("MetaModel.train() passes embargo=LOOKAHEAD to the holdout split",
          "embargo=LOOKAHEAD" in src)
    check("MetaModel.train() passes the same LOOKAHEAD to _prep()",
          "lookahead=LOOKAHEAD" in src)


def test_defect2_applied_at_ensemble_and_specialist_sites():
    """Confirms the fix is wired into the other two identified sites,
    not just MetaModel."""
    import quantex_engine as qe
    import inspect
    src_ensemble = inspect.getsource(qe.EnsemblePredictionEngine.train)
    check("EnsemblePredictionEngine.train() passes embargo=1",
          "embargo=1" in src_ensemble)
    src_specialist = inspect.getsource(qe.AdaptiveRegimeSwitcher.train_specialists)
    check("AdaptiveRegimeSwitcher.train_specialists() passes embargo=1",
          "embargo=1" in src_specialist)


# ── Adversarial holdout-mutation tests (installation & reproducibility
# remediation pass, item 15): deliberately change ONLY the holdout
# portion of the data while training data stays byte-identical.
# Nothing training-derived should change as a result. Scoped to the
# two genuinely deterministic pieces MetaModel.train() produces
# (feat_selector.selected, scaler.center_/scale_) -- the models
# themselves have no fixed random_state (confirmed by direct source
# search), so model weights/predictions are not a clean basis for a
# bit-exact comparison and are correctly excluded from this check.
# ─────────────────────────────────────────────────────────────────────

def _build_base_df(n=800, seed=55):
    """A realistic-shaped dataset with genuine signal in several
    features, used as the shared TRAINING portion for the adversarial
    holdout-mutation tests below."""
    import quantex_engine as qe
    rng = np.random.default_rng(seed)
    close = 60000 + np.cumsum(rng.normal(0, 50, n))
    df = pd.DataFrame(index=pd.date_range("2024-01-01", periods=n, freq="1h", tz="UTC"))
    df["close"] = close
    df["open"] = close + rng.normal(0, 5, n)
    df["high"] = df[["open", "close"]].max(axis=1) + abs(rng.normal(5, 3, n))
    df["low"]  = df[["open", "close"]].min(axis=1) - abs(rng.normal(5, 3, n))
    df["volume"] = abs(rng.normal(100, 20, n))
    for col in qe.FEATURE_COLS:
        df[col] = rng.normal(0, 1, n)
    # Give a couple of features genuine, consistent predictive power
    # so feature selection has something real to converge on (not
    # picking whatever noise passes the threshold by chance).
    fwd_return = df["close"].pct_change(1).shift(-1).fillna(0)
    df["rsi"] = (fwd_return.values * 800) + rng.normal(0, 0.3, n)
    df["atr_ratio"] = (fwd_return.values * 600) + rng.normal(0, 0.4, n)
    return df


def test_adversarial_holdout_mutation_does_not_change_selected_features():
    import quantex_engine as qe
    if not (qe.XGB_OK and qe.SKLEARN_OK):
        print("[SKIP] xgboost/sklearn not available in this environment")
        return

    df_a = _build_base_df()
    boundary = int(len(df_a) * 0.85)  # matches HOLDOUT_FRAC's own boundary logic

    # df_b: byte-identical TRAINING portion, COMPLETELY different
    # (unrelated random noise) HOLDOUT portion.
    df_b = df_a.copy()
    rng2 = np.random.default_rng(999)
    holdout_slice = df_b.index[boundary:]
    for col in qe.FEATURE_COLS:
        df_b.loc[holdout_slice, col] = rng2.normal(50, 500, len(holdout_slice))
    df_b.loc[holdout_slice, "close"] = 999999.0  # wildly different price regime

    check("fixture sanity: training portions are genuinely byte-identical",
          df_a.iloc[:boundary].equals(df_b.iloc[:boundary]))
    check("fixture sanity: holdout portions are genuinely different",
          not df_a.iloc[boundary:][qe.FEATURE_COLS].equals(df_b.iloc[boundary:][qe.FEATURE_COLS]))

    mm_a = qe.MetaModel(model_dir=tempfile.mkdtemp())
    mm_a.train(df_a)
    mm_b = qe.MetaModel(model_dir=tempfile.mkdtemp())
    mm_b.train(df_b)

    check("selected features are IDENTICAL despite a completely "
         "mutated holdout (this test would FAIL against the "
         "pre-remediation implementation, where holdout-window "
         "correlation could influence which features get selected)",
         sorted(mm_a.feat_selector.selected) == sorted(mm_b.feat_selector.selected))


def test_adversarial_holdout_mutation_does_not_change_scaler():
    import quantex_engine as qe
    if not (qe.XGB_OK and qe.SKLEARN_OK):
        print("[SKIP] xgboost/sklearn not available in this environment")
        return

    df_a = _build_base_df(seed=77)
    boundary = int(len(df_a) * 0.85)
    df_b = df_a.copy()
    rng2 = np.random.default_rng(888)
    holdout_slice = df_b.index[boundary:]
    for col in qe.FEATURE_COLS:
        df_b.loc[holdout_slice, col] = rng2.normal(-200, 900, len(holdout_slice))

    mm_a = qe.MetaModel(model_dir=tempfile.mkdtemp())
    mm_a.train(df_a)
    mm_b = qe.MetaModel(model_dir=tempfile.mkdtemp())
    mm_b.train(df_b)

    check("scaler was fitted in both runs (comparison is meaningful)",
          mm_a.scaler is not None and mm_b.scaler is not None)
    check("scaler.center_ (median, RobustScaler) is IDENTICAL despite "
         "a completely mutated holdout -- proves the scaler is fit "
         "strictly on the training slice",
         np.allclose(mm_a.scaler.center_, mm_b.scaler.center_))
    check("scaler.scale_ (IQR, RobustScaler) is IDENTICAL despite a "
         "completely mutated holdout",
         np.allclose(mm_a.scaler.scale_, mm_b.scaler.scale_))


def test_adversarial_holdout_mutation_does_not_change_ic_scores():
    """A finer-grained version of the same check: not just the final
    selected list, but every individual feature's computed IC score
    must be unaffected by a holdout mutation."""
    import quantex_engine as qe
    if not (qe.XGB_OK and qe.SKLEARN_OK):
        print("[SKIP] xgboost/sklearn not available in this environment")
        return

    df_a = _build_base_df(seed=33)
    boundary = int(len(df_a) * 0.85)
    df_b = df_a.copy()
    rng2 = np.random.default_rng(111)
    holdout_slice = df_b.index[boundary:]
    for col in qe.FEATURE_COLS:
        df_b.loc[holdout_slice, col] = rng2.normal(0, 50, len(holdout_slice))

    mm_a = qe.MetaModel(model_dir=tempfile.mkdtemp())
    mm_a.train(df_a)
    mm_b = qe.MetaModel(model_dir=tempfile.mkdtemp())
    mm_b.train(df_b)

    ic_a, ic_b = mm_a.feat_selector.ic_scores, mm_b.feat_selector.ic_scores
    check("every feature's IC score is present in both runs",
          set(ic_a.keys()) == set(ic_b.keys()) and len(ic_a) > 0)
    all_match = all(abs(ic_a[k] - ic_b.get(k, float("nan"))) < 1e-9 for k in ic_a)
    check("every individual feature's IC score is bit-for-bit "
         "unaffected by a completely mutated holdout",
         all_match)


if __name__ == "__main__":
    test_adversarial_leaked_feature_not_selected()
    test_genuinely_predictive_feature_still_selected()
    test_chronological_split_unchanged()
    test_scaler_still_fitted_train_only()
    test_walk_forward_validation_engine_unaffected()
    test_holdout_frac_constant_cannot_drift()
    test_defect2_no_embargo_shows_the_original_contamination()
    test_defect2_embargo_closes_the_boundary_gap()
    test_defect2_embargo_defaults_to_zero_backward_compatible()
    test_defect2_applied_at_metamodel_train_site()
    test_defect2_applied_at_ensemble_and_specialist_sites()
    test_adversarial_holdout_mutation_does_not_change_selected_features()
    test_adversarial_holdout_mutation_does_not_change_scaler()
    test_adversarial_holdout_mutation_does_not_change_ic_scores()

    print(f"\n{'='*60}")
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} check(s):")
        for f in FAILURES:
            print(f"  - {f}")
        sys.exit(1)
    else:
        print("ALL TESTS PASSED")
        sys.exit(0)
