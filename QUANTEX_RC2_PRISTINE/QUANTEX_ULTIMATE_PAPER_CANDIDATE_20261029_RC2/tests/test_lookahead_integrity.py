"""
tests/test_lookahead_integrity.py

BEHAVIOURAL proof (not code reading) that no feature used by any model may
depend on information later than its own timestamp:

  * MUTATION test: overwrite EVERY row after cut point c with garbage of a
    completely different scale, recompute the whole feature pipeline
    (FeatureEngine -> RegimeEngine -> SMCEngine, exactly as _get_data does),
    and require every FEATURE_COLS value for rows <= c to be bit-identical.
  * TRUNCATION test: features computed on df[:c+1] must equal the same rows
    computed on the full frame.
  * LABEL test: _prep() labels are forward-looking by exactly `lookahead`
    rows and the trailing rows with unknown labels are removed.
  * SPLIT test: holdout rows never overlap training rows (with embargo).

Scope: the primary-timeframe feature/regime/SMC pipeline and the training
split/label construction. (Multi-timeframe forming-candle handling and the
candle gate are covered by test_rs1_stabilization.py.)
"""
import sys, os, shutil
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
S = "/tmp/test_lookahead_scratch"; shutil.rmtree(S, ignore_errors=True); os.makedirs(S); os.chdir(S)
import numpy as np, pandas as pd
import quantex_engine as qe

FAILURES = []
def check(label, cond):
    print(f"[{'PASS' if cond else 'FAIL'}] {label}")
    if not cond: FAILURES.append(label)

def raw(seed, n):
    r = np.random.default_rng(seed)
    idx = pd.date_range("2024-01-01", periods=n, freq="5min", tz="UTC")
    p = np.maximum(30000 + np.cumsum(r.normal(0, 15, n)), 1000)
    return pd.DataFrame({"open": p + r.normal(0, 5, n), "high": p + r.uniform(0, 20, n),
                         "low": p - r.uniform(0, 20, n), "close": p,
                         "volume": r.uniform(10, 100, n)}, index=idx)

def pipeline(df):
    d = qe.FeatureEngine().build(df.copy())
    d = qe.RegimeEngine().detect(d)
    d = qe.SMCEngine().detect(d)
    return d

def aligned(a: pd.DataFrame, b: pd.DataFrame, upto):
    """Rows up to and including timestamp `upto`, aligned BY TIMESTAMP (the
    pipeline drops warm-up rows, so positional slicing would compare
    different candles). Returns (same_index, {col: identical?})."""
    a = a.loc[:upto]; b = b.loc[:upto]
    return a.index.equals(b.index), a, b

def same(a, b):
    return np.array_equal(a.to_numpy(dtype="float64"), b.to_numpy(dtype="float64"), equal_nan=True) \
        or np.allclose(a.to_numpy(dtype="float64"), b.to_numpy(dtype="float64"), rtol=0, atol=1e-9, equal_nan=True)

cols = list(qe.FEATURE_COLS)
N = 900
base = raw(11, N)
full = pipeline(base)
present = [c for c in cols if c in full.columns]
check(f"pipeline produced all {len(cols)} FEATURE_COLS", len(present) == len(cols))

print("=" * 70); print("MUTATION: garbage in the FUTURE must not change any past feature"); print("=" * 70)
for cut in (400, 650, 850):
    mut = base.copy()
    rng = np.random.default_rng(cut)
    fut = mut.index[cut + 1:]
    mut.loc[fut, ["open", "high", "low", "close"]] = rng.uniform(5, 500, (len(fut), 4)) * 1000
    mut.loc[fut, "volume"] = rng.uniform(1e6, 1e7, len(fut))
    out = pipeline(mut)
    ts = base.index[cut]
    idx_ok, fa, fb = aligned(full, out, ts)
    check(f"cut={cut}: same candles survive warm-up trimming up to the cut", idx_ok and len(fa) > 100)
    bad = [c for c in present if not same(fa[c], fb[c])]
    check(f"cut={cut}: all {len(present)} features for rows <= cut unchanged after mutating rows > cut",
          not bad)
    if bad: print("    LEAKING FEATURES:", bad)

print("=" * 70); print("TRUNCATION: feature at row t is the same with or without later data"); print("=" * 70)
for cut in (500, 700, 880):
    trunc = pipeline(base.iloc[:cut + 1])
    ts = base.index[cut]
    check(f"cut={cut}: the latest candle is NOT dropped by the pipeline (last row survives)",
          trunc.index[-1] == ts)
    idx_ok, fa, fb = aligned(full, trunc, ts)
    check(f"cut={cut}: same candles survive warm-up trimming", idx_ok and len(fa) > 100)
    bad = [c for c in present if not same(fa[c], fb[c])]
    check(f"cut={cut}: features on df[:cut+1] equal the same rows of the full computation", not bad)
    if bad: print("    LEAKING FEATURES:", bad)

print("=" * 70); print("LABELS + SPLIT"); print("=" * 70)
m = qe.MetaModel(model_dir=os.path.join(S, "m"))
os.makedirs(m.model_dir, exist_ok=True)
for la in (1, 3):
    X, y, feats = m._prep(full, lookahead=la)
    c = full["close"].to_numpy()
    expected = (c[la:] > c[:-la]).astype(int)          # labels that are actually knowable
    check(f"lookahead={la}: exactly {la} trailing unknown-label row(s) dropped",
          len(X) == len(full) - la and len(y) == len(X))
    check(f"lookahead={la}: every returned label equals 1[close[t+{la}] > close[t]]",
          np.array_equal(y, expected[:len(y)]))
Xa = np.arange(1000, dtype=float).reshape(-1, 1); ya = (np.arange(1000) % 2).astype(int)
Xt, yt, Xh, yh = qe.time_ordered_holdout_split(Xa, ya, holdout_frac=0.15, embargo=1)
check("holdout comes strictly AFTER training data in time", Xt.max() < Xh.min())
check("embargo leaves a gap of at least 1 row between train and holdout", Xh.min() - Xt.max() >= 2)
check("no row appears in both train and holdout", not (set(Xt.ravel()) & set(Xh.ravel())))

print("=" * 70)
if FAILURES:
    print(f"RESULT: {len(FAILURES)} FAILURE(S):"); [print("  -", f) for f in FAILURES]; sys.exit(1)
print("ALL TESTS PASSED"); sys.exit(0)
