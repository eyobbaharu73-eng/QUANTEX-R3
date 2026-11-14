"""
tests/test_restart_integrity.py

Regression suite proving the P1 restart-desynchronization defect (see audit
report) is fixed. Covers Tasks 1, 2, 3, 4, 5, 7 of the P1 fix mandate.
Test 6 (production SymbolWorker path) lives in a separate file since it
needs network mocking and is slower.

Run: python3 tests/test_restart_integrity.py
"""
import sys, os, shutil
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pandas as pd
import quantex_engine as qe

FAILURES = []


def check(label, cond):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {label}")
    if not cond:
        FAILURES.append(label)


def build_df(seed, n=1500):
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2024-01-01", periods=n, freq="5min", tz="UTC")
    price = 30000 + np.cumsum(rng.normal(0, 15, n))
    price = np.maximum(price, 1000)
    high = price + rng.uniform(0, 20, n)
    low  = price - rng.uniform(0, 20, n)
    openp = price + rng.normal(0, 5, n)
    vol  = rng.uniform(10, 100, n)
    d = pd.DataFrame({"open": openp, "high": high, "low": low,
                       "close": price, "volume": vol}, index=dates)
    feat = qe.FeatureEngine(); regime = qe.RegimeEngine(); smc = qe.SMCEngine()
    d = feat.build(d); d = regime.detect(d); d = smc.detect(d)
    return d


MODEL_DIR = "/tmp/test_restart_integrity_model"
shutil.rmtree(MODEL_DIR, ignore_errors=True)
os.makedirs(MODEL_DIR, exist_ok=True)
shutil.rmtree("brain_data", ignore_errors=True)

print("=" * 70)
print("TEST 1 -- normal save/load: identities, order, and predict all match")
print("=" * 70)
df_a = build_df(seed=1)
m1 = qe.MetaModel(model_dir=MODEL_DIR)
stats1 = m1.train(df_a, n_splits=3)
check("train() completed", stats1.get("status") == "complete")
check("fitted_features populated after train()", len(m1.fitted_features) > 0)
original_features = list(m1.fitted_features)
m1.save()
check("fitted_features.pkl was written", os.path.exists(f"{MODEL_DIR}/fitted_features.pkl"))

m2 = qe.MetaModel(model_dir=MODEL_DIR)
m2.load()
check("load() sets trained=True on a valid bundle", m2.trained is True)
check("loaded fitted_features EXACTLY matches original (identity+order)",
      m2.fitted_features == original_features)
check("load() also resyncs feat_selector.selected to match",
      m2.feat_selector.selected == original_features)

d, p, c = m2.predict(df_a)
check("predict() on a freshly-loaded, consistent model returns status 'ok' "
      "(the safety fallback was NOT triggered -- this is the correct signal "
      "to check; the numeric output itself can legitimately be 0.5/neutral "
      "on structureless synthetic data even when the guard passes cleanly)",
      m2.last_predict_status == "ok")


print()
print("=" * 70)
print("TEST 2 -- same-count/different-column attack is rejected, not silently accepted")
print("=" * 70)
n_exp = len(m2.fitted_features)
all_cols = [c for c in qe.FEATURE_COLS if c not in m2.fitted_features]
if len(all_cols) >= 1:
    # ONE column swapped for an unused one: same count, different identity -- the
    # subtlest form of the attack, and always constructible.
    wrong_same_count = list(m2.fitted_features[:-1]) + [all_cols[0]]
    m2.feat_selector.selected = wrong_same_count
    d2, p2, c2 = m2.predict(df_a)
    check("same-count-different-columns is REJECTED (status='feature_mismatch')",
          m2.last_predict_status == "feature_mismatch")
    check("rejected prediction returns the safe neutral tuple, not a fabricated one",
          (d2, p2, c2) == (0, 0.5, 0.0))
else:
    print("[SKIP] not enough remaining FEATURE_COLS to build a disjoint same-count set "
          "in this run (non-fatal, data-dependent)")
# restore correct state for subsequent tests
m2.feat_selector.selected = list(original_features)


print()
print("=" * 70)
print("TEST 3 -- different-count mismatch is still handled safely")
print("=" * 70)
m2.feat_selector.selected = list(original_features)[:-3]  # shorter, still a subset
d3, p3, c3 = m2.predict(df_a)
check("different-count mismatch is REJECTED (status='feature_mismatch')",
      m2.last_predict_status == "feature_mismatch")
check("different-count mismatch returns safe neutral tuple",
      (d3, p3, c3) == (0, 0.5, 0.0))
m2.feat_selector.selected = list(original_features)  # restore


print()
print("=" * 70)
print("TEST 4 -- update/retrain atomicity: after a real retrain, selector/scaler/")
print("          models/fitted_features all move together and predict() works again")
print("=" * 70)
df_b = build_df(seed=2)  # different data -> retrain will very likely reselect differently
dataset_before = m2.model_meta.get("dataset_id")
version_before = m2.model_meta.get("model_version")
# retrain_every=1 makes every update() a refit; several calls so one definitely fires.
for _ in range(3):
    m2.update(df_b, retrain_every=1)
check("a retrain actually ran: the model was refit on a different training frame "
      "(dataset fingerprint changed) and is in the 'trained' state",
      m2.model_state == "trained" and m2.model_meta.get("dataset_id") != dataset_before
      and m2.model_meta.get("dataset_id") is not None)
check("after retrain, feat_selector.selected EXACTLY matches the new fitted_features",
      m2.feat_selector.selected == m2.fitted_features)
d4, p4, c4 = m2.predict(df_b)
check("predict() immediately after a retrain succeeds (status='ok'), proving "
      "atomicity — no stale mismatch window right after a retrain",
      m2.last_predict_status == "ok")


print()
print("=" * 70)
print("TEST 5 -- restart simulation with genuinely different post-restart data")
print("=" * 70)
df_train = build_df(seed=42)
m5a = qe.MetaModel(model_dir=MODEL_DIR)
stats5 = m5a.train(df_train, n_splits=3)
check("(setup) train() completed for restart simulation", stats5.get("status") == "complete")
trained_features_5 = list(m5a.fitted_features)
m5a.save()
del m5a  # simulate process destruction

df_restart = build_df(seed=777)  # genuinely different window: "time has passed"
m5b = qe.MetaModel(model_dir=MODEL_DIR)
m5b.load()
check("post-restart load() restores the exact pre-crash fitted_features",
      m5b.fitted_features == trained_features_5)
d5, p5, c5 = m5b.predict(df_restart)
check("first predict() after restart, on NEW data, succeeds immediately "
      "(status='ok') because load() resynced the selector",
      m5b.last_predict_status == "ok")

# Now: one production-style update() cycle on the new data, WITHOUT forcing a
# retrain (large retrain_every) -- this is the exact scenario that silently
# corrupted predictions before the fix.
m5b.update(df_restart, retrain_every=10_000)
reselected_5 = list(m5b.feat_selector.selected)
d6, p6, c6 = m5b.predict(df_restart)
if reselected_5 == trained_features_5:
    check("update() happened to reselect the identical feature set -- predict() "
          "correctly stays 'ok'", m5b.last_predict_status == "ok")
else:
    check("update() reselected a DIFFERENT feature set on new data, and predict() "
          "correctly and safely refuses (status='feature_mismatch') rather than "
          "silently using the mismatched columns",
          m5b.last_predict_status == "feature_mismatch")
    check("refused prediction is the safe neutral tuple", (d6, p6, c6) == (0, 0.5, 0.0))


print()
print("=" * 70)
print("TEST 7 -- paper-safety regression (re-run of the prior hostile-exchange checks)")
print("=" * 70)
cfg = dict(qe.CONFIG)
cfg["dry_run"] = True
engine = qe.ExecutionEngine(cfg)
check("ExecutionEngine._ex is still None under dry_run=True (unaffected by this fix)",
      engine._ex is None)


class HostileExchange:
    def __getattr__(self, name):
        def _boom(*a, **k):
            raise AssertionError(f"HOSTILE EXCHANGE: {name} called under paper mode!")
        return _boom


engine._ex = HostileExchange()
result = engine.place_order("BTC/USDT", "buy", 0.001, "market", 50000.0)
check("place_order() under dry_run=True still never touches a hostile exchange "
      "(paper-safety unaffected by the MetaModel persistence fix)",
      result.is_dry_run is True and result.success is True)

broker = qe.BrokerAdapter(mode="paper", executor=None)
r = broker.place_order("BTC/USDT", "buy", 0.001, 50000.0, 49000.0, 51000.0)
check("BrokerAdapter(mode='paper') still returns success with mode='paper'",
      r.get("success") is True and r.get("mode") == "paper")
r_real = qe.BrokerAdapter(mode="real").place_order(
    "BTC/USDT", "buy", 0.001, 50000.0, 49000.0, 51000.0)
check("BrokerAdapter(mode='real') is still an unimplemented stub returning failure",
      r_real.get("success") is False)


print()
print("=" * 70)
if FAILURES:
    print(f"RESULT: {len(FAILURES)} FAILURE(S):")
    for f in FAILURES:
        print(f"  - {f}")
    sys.exit(1)
else:
    print("ALL TESTS PASSED")
    sys.exit(0)
