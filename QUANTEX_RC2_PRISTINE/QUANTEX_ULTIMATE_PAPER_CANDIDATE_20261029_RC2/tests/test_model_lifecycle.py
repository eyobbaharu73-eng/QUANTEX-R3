"""
tests/test_model_lifecycle.py

Model lifecycle (mandate #4/#5): every MetaModel is in exactly one of
  untrained | trained | loaded | invalid
and an INVALID / corrupted / partially written bundle can never be silently
used. Also proves the model input contract (feature identity/order), the
calibration-state pairing, and that predict() scores the LATEST closed candle.
"""
import sys, os, shutil, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
S = "/tmp/test_model_lifecycle_scratch"; shutil.rmtree(S, ignore_errors=True); os.makedirs(S); os.chdir(S)
import numpy as np, pandas as pd, logging
import quantex_engine as qe
logging.getLogger().setLevel(logging.CRITICAL)

FAILURES = []
def check(label, cond):
    print(f"[{'PASS' if cond else 'FAIL'}] {label}")
    if not cond: FAILURES.append(label)

def frame(seed, n=1500):
    r = np.random.default_rng(seed)
    idx = pd.date_range("2024-01-01", periods=n, freq="5min", tz="UTC")
    p = np.maximum(30000 + np.cumsum(r.normal(0, 15, n)), 1000)
    d = pd.DataFrame({"open": p + r.normal(0, 5, n), "high": p + r.uniform(0, 20, n),
                      "low": p - r.uniform(0, 20, n), "close": p, "volume": r.uniform(10, 100, n)}, index=idx)
    d = qe.FeatureEngine().build(d); d = qe.RegimeEngine().detect(d); return qe.SMCEngine().detect(d)

NEUTRAL = (0, 0.5, 0.0)
def fresh_env(tag):
    shutil.rmtree("brain_data", ignore_errors=True)
    d = os.path.join(S, tag); shutil.rmtree(d, ignore_errors=True); os.makedirs(d); return d

df_a, df_b = frame(1), frame(2)

print("=" * 70); print("1 -- untrained -> trained"); print("=" * 70)
d = fresh_env("m1"); m = qe.MetaModel(model_dir=d)
check("new model is 'untrained' and predicts neutral with status 'untrained'",
      m.model_state == "untrained" and m.predict(df_a) == NEUTRAL and m.last_predict_status == "untrained")
st = m.train(df_a, n_splits=3)
check("train() completes", st.get("status") == "complete")
ms = m.model_status()
check("state is 'trained' with full provenance metadata",
      ms["state"] == "trained" and ms["model_version"] and ms["trained_at"] and ms["dataset_id"]
      and ms["n_features"] == len(m.fitted_features) > 0)
check("dataset id is reproducible for the same frame and differs for another",
      m._dataset_fingerprint(df_a) == m._dataset_fingerprint(df_a.copy())
      and m._dataset_fingerprint(df_a) != m._dataset_fingerprint(df_b))
check("metadata records the training contract (lookahead, holdout fraction, calibrated flag)",
      m.model_meta["lookahead"] == 1 and m.model_meta["holdout_frac"] == 0.15
      and isinstance(m.model_meta["calibrated"], bool))

print("=" * 70); print("2 -- save -> load ('loaded', verified)"); print("=" * 70)
check("save() succeeds", m.save() is True)
files = set(os.listdir(d))
check("bundle has every artifact + integrity manifest and no temp files",
      {"xgb.pkl", "rf.pkl", "scaler.pkl", "fitted_features.pkl", "model_meta.json"} <= files
      and not any(f.endswith(".tmp") for f in files))
man = json.load(open(os.path.join(d, "model_meta.json")))
check("manifest holds a SHA-256 for each artifact and the model provenance",
      all(len(man["artifacts"][k]) == 64 for k in ("xgb.pkl", "rf.pkl", "scaler.pkl", "fitted_features.pkl"))
      and man["model_version"] == ms["model_version"] and man["dataset_id"] == ms["dataset_id"])
m2 = qe.MetaModel(model_dir=d); m2.load()
check("verified bundle loads as 'loaded' with identical feature identity+order and metadata",
      m2.model_state == "loaded" and m2.trained and m2.fitted_features == m.fitted_features
      and m2.model_meta["model_version"] == ms["model_version"])
m2.predict(df_a)
check("a loaded model predicts through the normal path (status 'ok')", m2.last_predict_status == "ok")

print("=" * 70); print("3 -- invalid / corrupted bundles are rejected, never silently used"); print("=" * 70)
def invalid_after(mutator, tag):
    dd = fresh_env(tag); mm = qe.MetaModel(model_dir=dd); mm.train(df_a, n_splits=3); mm.save()
    mutator(dd, mm)
    x = qe.MetaModel(model_dir=dd); x.load(); return x
x = invalid_after(lambda dd, mm: open(os.path.join(dd, "xgb.pkl"), "ab").write(b"\x00"), "tamper")
check("tampered artifact -> state 'invalid', trained=False", x.model_state == "invalid" and not x.trained
      and "xgb.pkl" in x.invalid_reason)
check("invalid model predicts NEUTRAL with status 'invalid' (not 'untrained')",
      x.predict(df_a) == NEUTRAL and x.last_predict_status == "invalid")
check("invalid model refuses to save", x.save() is False)
x = invalid_after(lambda dd, mm: os.remove(os.path.join(dd, "rf.pkl")), "missing")
check("missing artifact -> invalid", x.model_state == "invalid" and "rf.pkl" in x.invalid_reason)
x = invalid_after(lambda dd, mm: os.remove(os.path.join(dd, "model_meta.json")), "nomanifest")
check("legacy bundle without manifest -> invalid", x.model_state == "invalid" and "manifest" in x.invalid_reason)
x = invalid_after(lambda dd, mm: open(os.path.join(dd, "model_meta.json"), "w").write("{oops"), "badjson")
check("corrupt manifest -> invalid", x.model_state == "invalid")
def half_written(dd, mm):
    # simulate a crash mid-save of a NEWER model: only its scaler reached disk
    other = qe.MetaModel(model_dir=os.path.join(S, "other")); os.makedirs(other.model_dir, exist_ok=True)
    other.train(df_b, n_splits=3); other.save()
    shutil.copy(os.path.join(other.model_dir, "scaler.pkl"), os.path.join(dd, "scaler.pkl"))
x = invalid_after(half_written, "partial")
check("partially written (mixed old/new) bundle -> invalid", x.model_state == "invalid" and "scaler.pkl" in x.invalid_reason)
def calibrator_swapped(dd, mm):
    # another training run in the same symbol dir overwrites the calibrator file
    o = qe.MetaModel(model_dir=os.path.join(S, "other2")); os.makedirs(o.model_dir, exist_ok=True)
    o.train(df_b, n_splits=3)
x = invalid_after(calibrator_swapped, "calswap")
check("calibrator that no longer belongs to the bundle -> invalid",
      x.model_state == "invalid" and "calibrator" in x.invalid_reason)
x = invalid_after(lambda dd, mm: None, "recover")
check("(control) an untouched bundle still loads", x.model_state == "loaded")

print("=" * 70); print("4 -- recovery: invalid -> retrain -> trained -> saved -> loaded"); print("=" * 70)
dd = fresh_env("rec"); mm = qe.MetaModel(model_dir=dd); mm.train(df_a, n_splits=3); mm.save()
open(os.path.join(dd, "scaler.pkl"), "ab").write(b"junk")
r = qe.MetaModel(model_dir=dd); r.load()
check("corrupted bundle detected", r.model_state == "invalid" and not r.trained)
r.train(df_b, n_splits=3)
check("retraining moves invalid -> trained and clears the reason",
      r.model_state == "trained" and r.trained and r.invalid_reason == "")
check("the recovered model saves and reloads cleanly", r.save() is True and
      (lambda q: (q.load(), q.model_state)[1])(qe.MetaModel(model_dir=dd)) == "loaded")

print("=" * 70); print("5 -- input contract + data flow"); print("=" * 70)
dd = fresh_env("io"); mm = qe.MetaModel(model_dir=dd); mm.train(df_a, n_splits=3)
seen = {}
orig = mm.scaler.transform
mm.scaler.transform = lambda X, *a, **k: (seen.__setitem__("X", np.array(X)), orig(X, *a, **k))[1]
mm.predict(df_a)
last = df_a[mm.fitted_features].iloc[-1].to_numpy(dtype="float64")
prev = df_a[mm.fitted_features].iloc[-2].to_numpy(dtype="float64")
check("predict() scores the LATEST closed candle (was: the second-to-last)",
      np.array_equal(seen["X"][0], last) and not np.array_equal(seen["X"][0], prev))
mm.scaler.transform = orig
bad = df_a.copy(); bad.iloc[-1, bad.columns.get_loc(mm.fitted_features[0])] = np.nan
res = mm.predict(bad)
check("NaN in the latest feature row -> neutral with status 'input_invalid'",
      res == NEUTRAL and mm.last_predict_status == "input_invalid")
mm.feat_selector.selected = [c for c in qe.FEATURE_COLS if c not in mm.fitted_features][:len(mm.fitted_features)]
res = mm.predict(df_a)
check("same-count/different-column selection -> 'feature_mismatch' neutral",
      res == NEUTRAL and mm.last_predict_status == "feature_mismatch")
st = mm.model_status()
check("model_status() exposes state, reason, version, feature count, last predict status",
      all(k in st for k in ("state", "invalid_reason", "model_version", "n_features", "last_predict_status")))

print("=" * 70); print("6 -- selection drift: the feature set only changes atomically with a refit"); print("=" * 70)
dd = fresh_env("drift"); mm = qe.MetaModel(model_dir=dd); mm.train(df_a, n_splits=3)
frozen = list(mm.fitted_features)
for _ in range(120):                       # > 2x FeatureSelector.UPDATE_INTERVAL (48), never reaching a retrain
    mm.update(df_b, retrain_every=10_000)
check("120 update() cycles on different data leave the selection and fitted features untouched",
      mm.feat_selector.selected == frozen and mm.fitted_features == frozen)
mm.predict(df_a)
check("...so the model keeps predicting for real (status 'ok', never a silent neutral window)",
      mm.last_predict_status == "ok")
mm.update(df_b, retrain_every=1)           # forces a genuine refit
check("a refit re-selects features on the pre-holdout slice and stays consistent with the new fit",
      mm.feat_selector.selected == mm.fitted_features and mm.model_state == "trained")
mm.predict(df_b)
check("...and predicts immediately after the refit (status 'ok')", mm.last_predict_status == "ok")
fs = qe.FeatureSelector()
fs.update(df_a.iloc[:1000], qe.FEATURE_COLS)
n1 = fs._call_count
fs.selected = ["sentinel"]
fs.update(df_a.iloc[:1000], qe.FEATURE_COLS)
check("throttled call returns the cached selection (unchanged behavior)", fs.selected == ["sentinel"])
fs.update(df_a.iloc[:1000], qe.FEATURE_COLS, force=True)
check("force=True recomputes regardless of the throttle", fs.selected != ["sentinel"])

print("=" * 70)
if FAILURES:
    print(f"RESULT: {len(FAILURES)} FAILURE(S):"); [print("  -", f) for f in FAILURES]; sys.exit(1)
print("ALL TESTS PASSED"); sys.exit(0)
