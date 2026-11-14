#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════════════════════╗
║   STAGE V VALIDATION HARNESS                                         ║
║   Run this before trusting any paper-trading evidence, and again     ║
║   before any future code change is considered safe to deploy.        ║
╚══════════════════════════════════════════════════════════════════════╝

This is not a test framework re-implementation — it is a thin,
dependency-free runner (stdlib + the packages quantex_engine.py already
requires) that:

  1. Runs every Stage V regression test in tests/test_finding*.py and
     reports pass/fail per finding, not just an aggregate.
  2. Runs PipelineParityValidator — a set of checks that go beyond unit
     tests to verify a specific, previously-false claim is now true:
     "the model/scaler/position-sizer that gets validated is the exact
     one that gets deployed." This is checked by construction (same
     object identity across train -> holdout-score -> predict) rather
     than by inference from behavior.
  3. Runs static checks: syntax (ast.parse), pyflakes, import
     verification, and a frontend/backend route cross-reference if
     app.py/multi_symbol.py/templates are present.
  4. Produces one machine-readable JSON report and one human-readable
     summary, both written to disk, so "did Stage V actually pass" has
     a durable, timestamped answer rather than living only in a chat
     transcript.

Usage:
    python3 stage_v_validation.py                # full run
    python3 stage_v_validation.py --quick         # skip slow ML fits
"""

from __future__ import annotations

import argparse
import ast
import importlib
import json
import os
import subprocess
import sys
import traceback
from datetime import datetime
from typing import Dict, List, Optional, Tuple

THIS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, THIS_DIR)

RESULTS: Dict[str, dict] = {}


def _record(section: str, name: str, passed: Optional[bool], detail: str = "", exc: Optional[str] = None):
    """
    passed: True = genuinely ran and succeeded. False = genuinely ran and
    failed (or failed to run when it should have been able to). None =
    tool/dependency not available in this environment -- explicitly
    NOT counted as a pass. This distinction exists specifically because
    a prior version of this file's pyflakes check silently counted
    "pyflakes not installed" as a clean pass -- see run_static_checks().
    """
    RESULTS.setdefault(section, [])
    RESULTS[section].append({
        "name": name, "passed": passed, "detail": detail, "error": exc,
    })
    status = "PASS" if passed is True else ("SKIPPED" if passed is None else "FAIL")
    print(f"  [{status}] {name}" + (f" — {detail}" if detail else ""))
    if exc:
        print(f"         {exc.splitlines()[-1] if exc else ''}")


# ═══════════════════════════════════════════════════════════════════════
# 1. STATIC CHECKS
# ═══════════════════════════════════════════════════════════════════════
def run_static_checks():
    print("\n=== 1. STATIC CHECKS (syntax, pyflakes, imports) ===")
    py_files = [f for f in os.listdir(THIS_DIR) if f.endswith(".py")
               and f not in ("stage_v_validation.py",)]

    for fname in sorted(py_files):
        path = os.path.join(THIS_DIR, fname)
        try:
            ast.parse(open(path).read())
            _record("static", f"ast.parse: {fname}", True)
        except SyntaxError as exc:
            _record("static", f"ast.parse: {fname}", False, exc=str(exc))

    # BUG (found via independent audit, confirmed by direct reproduction):
    # `python -m pyflakes <file>` when pyflakes is NOT installed does not
    # raise FileNotFoundError from subprocess.run() -- sys.executable
    # itself exists, so the subprocess starts fine, prints
    # "No module named pyflakes" to STDERR, and exits non-zero. The
    # previous version of this function only ever inspected `stdout`
    # (which is empty in that case) and never checked `returncode`, so a
    # missing-pyflakes environment silently produced
    # `_record(..., True, detail="clean (cosmetic-only findings filtered)")`
    # -- a false PASS. Confirmed by direct reproduction: an environment
    # with pyflakes genuinely absent produced `returncode=1, stdout=''`,
    # which the old code recorded as a clean pass. Fixed below by
    # detecting availability up front via importlib, so "not installed"
    # is its own explicit, non-passing state (see _record's `None`).
    import importlib.util
    pyflakes_available = importlib.util.find_spec("pyflakes") is not None
    if not pyflakes_available:
        for fname in sorted(py_files):
            _record("static", f"pyflakes: {fname}", None,
                    detail="SKIPPED — pyflakes not installed in this "
                           "environment (pip install pyflakes). This is "
                           "an environment gap, not a code defect, and is "
                           "NOT counted as a pass.")
    else:
        for fname in sorted(py_files):
            path = os.path.join(THIS_DIR, fname)
            try:
                result = subprocess.run(
                    [sys.executable, "-m", "pyflakes", path],
                    capture_output=True, text=True, timeout=60)
                lines = [l for l in result.stdout.splitlines()
                        if "imported but unused" not in l
                        and "f-string is missing" not in l
                        and "redefinition of unused 'math'" not in l]
                if result.returncode not in (0, 1):
                    # pyflakes' own exit codes are 0 (clean) or 1 (findings
                    # present); anything else means pyflakes itself didn't
                    # run as expected -- treat as a genuine failure, not a
                    # silent pass.
                    _record("static", f"pyflakes: {fname}", False,
                            detail=f"unexpected exit code {result.returncode}",
                            exc=result.stderr[:500])
                elif lines:
                    _record("static", f"pyflakes: {fname}", False,
                            detail=f"{len(lines)} non-cosmetic finding(s)",
                            exc="\n".join(lines[:10]))
                else:
                    _record("static", f"pyflakes: {fname}", True,
                            detail="clean (cosmetic-only findings filtered)")
            except Exception as exc:
                _record("static", f"pyflakes: {fname}", False,
                        exc=f"pyflakes invocation failed unexpectedly: {exc}")

    for modname in ("quantex_engine", "multi_symbol", "app"):
        path = os.path.join(THIS_DIR, f"{modname}.py")
        if not os.path.exists(path):
            _record("static", f"import: {modname}", False, detail="file not present, skipped")
            continue
        try:
            if modname in sys.modules:
                importlib.reload(sys.modules[modname])
            else:
                importlib.import_module(modname)
            _record("static", f"import: {modname}", True)
        except Exception:
            _record("static", f"import: {modname}", False, exc=traceback.format_exc())


# ═══════════════════════════════════════════════════════════════════════
# 2. REGRESSION TEST SUITE (per-finding)
# ═══════════════════════════════════════════════════════════════════════
def run_regression_tests():
    print("\n=== 2. REGRESSION TESTS (per Stage V finding) ===")
    tests_dir = os.path.join(THIS_DIR, "tests")
    if not os.path.isdir(tests_dir):
        _record("regression", "tests/ directory", False, detail="not found")
        return

    test_files = sorted(f for f in os.listdir(tests_dir)
                        if f.startswith("test_") and f.endswith(".py"))
    for fname in test_files:
        path = os.path.join(tests_dir, fname)
        try:
            existing_pp = os.environ.get("PYTHONPATH", "")
            combined_pp = f"{THIS_DIR}{os.pathsep}{existing_pp}" if existing_pp else THIS_DIR
            result = subprocess.run(
                [sys.executable, path],
                capture_output=True, text=True, timeout=180,
                env={**os.environ, "PYTHONPATH": combined_pp})
            passed = result.returncode == 0 and "ALL TESTS PASSED" in result.stdout
            _record("regression", fname, passed,
                    exc=None if passed else (result.stdout[-1500:] + result.stderr[-1500:]))
        except subprocess.TimeoutExpired:
            _record("regression", fname, False, exc="timed out after 180s")
        except Exception as exc:
            _record("regression", fname, False, exc=str(exc))


# ═══════════════════════════════════════════════════════════════════════
# 3. PIPELINE PARITY VALIDATOR
# ═══════════════════════════════════════════════════════════════════════
class PipelineParityValidator:
    """
    Verifies, by construction rather than inference, that the specific
    false claim identified as Finding #2 in the Stage V audit is now
    false-negative-free: the object whose accuracy gets reported is the
    exact object used for live prediction. This is checked via Python
    object identity (`is`), the strongest possible form of this check —
    weaker checks (e.g. "do the hyperparameters match") can't rule out
    a silent re-fit between validation and deployment.
    """

    def __init__(self):
        self.results: List[Tuple[str, bool, str]] = []

    def _check(self, name: str, condition: bool, detail: str = ""):
        self.results.append((name, condition, detail))
        status = "PASS" if condition else "FAIL"
        print(f"  [{status}] {name}" + (f" — {detail}" if detail else ""))

    def run(self, quick: bool = False):
        print("\n=== 3. PIPELINE PARITY VALIDATOR ===")
        import numpy as np
        import pandas as pd
        import quantex_engine as qe

        n = 400 if quick else 1500
        rng = np.random.default_rng(99)
        idx = pd.date_range("2024-01-01", periods=n, freq="5min", tz="UTC")
        price = 100 + np.cumsum(rng.standard_normal(n) * 0.1)
        df = pd.DataFrame({
            "open": price, "high": price + np.abs(rng.standard_normal(n) * 0.05),
            "low": price - np.abs(rng.standard_normal(n) * 0.05),
            "close": price + rng.standard_normal(n) * 0.02,
            "volume": rng.random(n) * 1000 + 100,
        }, index=idx)
        binary_cols = {"bos_bull", "bos_bear", "in_bull_fvg", "in_bear_fvg",
                       "liq_sweep_bull", "liq_sweep_bear", "macd_bull_cross",
                       "macd_bear_cross", "vol_spike", "vol_strong",
                       "vol_expanding", "vol_compressing", "session_london",
                       "session_ny", "ny_open", "is_weekend"}
        for col in qe.FEATURE_COLS:
            if col not in df.columns:
                df[col] = (rng.integers(0, 2, n) if col in binary_cols
                          else rng.standard_normal(n))

        # ── MetaModel: same object trains, holdout-scores, and predicts ──
        if n >= 300:
            model = qe.MetaModel(model_dir="/tmp/stage_v_parity_check")
            stats = model.train(df, n_splits=3)
            xgb_after_train = model.xgb
            rf_after_train  = model.rf
            scaler_after_train = model.scaler
            model.predict(df)   # must not crash, must not silently re-fit
            self._check(
                "MetaModel: xgb object identity unchanged between "
                "train() and predict()",
                model.xgb is xgb_after_train)
            self._check(
                "MetaModel: rf object identity unchanged between "
                "train() and predict()",
                model.rf is rf_after_train)
            self._check(
                "MetaModel: scaler object identity unchanged between "
                "train() and predict()",
                model.scaler is scaler_after_train)
            self._check(
                "MetaModel: train() reports a holdout_accuracy field",
                stats.get("holdout_accuracy") is not None,
                detail=f"holdout_accuracy={stats.get('holdout_accuracy')}")
        else:
            print("  [SKIP] MetaModel parity check (need >=300 rows)")

        # ── Backtester: real PositionSizer, not a hardcoded constant ──
        cfg = dict(qe.CONFIG)
        bt = qe.Backtester(cfg)
        self._check(
            "Backtester owns a real PositionSizer instance",
            isinstance(bt.sizer, qe.PositionSizer))

        # ── ReadinessGate: power-aware gating wired to significance test ──
        gate = qe.ReadinessGate()
        self._check(
            "ReadinessGate no longer hard-codes MIN_WIN_RATE as the "
            "statistical criterion",
            not hasattr(gate, "MIN_WIN_RATE"),
            detail="MIN_WIN_RATE should be removed in favor of the "
                   "power-aware significance gate")
        self._check(
            "ReadinessGate exposes MIN_STATISTICAL_POWER",
            hasattr(gate, "MIN_STATISTICAL_POWER"))

        # ── Sharpe annualization: real trade-frequency derivation exists ──
        self._check(
            "infer_annualization_factor() is a real, callable, "
            "timestamp-driven function (not a fixed constant)",
            callable(getattr(qe, "infer_annualization_factor", None)))
        from datetime import datetime as _dt, timedelta as _td
        daily_times = [_dt(2024, 1, i + 1) for i in range(30)]
        hourly_times = [_dt(2024, 1, 1) + _td(hours=i) for i in range(30)]
        f_daily = qe.infer_annualization_factor(daily_times)
        f_hourly = qe.infer_annualization_factor(hourly_times)
        self._check(
            "annualization factor genuinely differs by observed trade "
            "frequency (daily vs hourly trades)",
            abs(f_daily - f_hourly) > 1.0,
            detail=f"daily={f_daily:.2f} hourly={f_hourly:.2f}")

        # ── BayesianPositionSizer: not floored for a realistic edge ──
        sizer = qe.BayesianPositionSizer()
        r = sizer.compute(calibrated_prob=0.55, rr_ratio=1.5,
                          base_risk_pct=0.01, cfg={"max_kelly": 0.05})
        self._check(
            "BayesianPositionSizer does not floor a realistic 55% "
            "edge to the 0.10 minimum",
            r["multiplier"] > 0.5, detail=f"multiplier={r['multiplier']}")

        # ── RiskManager._positions: actually populated ──
        rm = qe.RiskManager({"initial_equity": 10000})
        rm.record_open("BTC/USDT", 1.0)
        self._check(
            "RiskManager._positions is populated by record_open()",
            "BTC/USDT" in rm._positions)

        n_pass = sum(1 for _, ok, _ in self.results if ok)
        n_total = len(self.results)
        print(f"\n  PipelineParityValidator: {n_pass}/{n_total} checks passed")
        return n_pass == n_total


# ═══════════════════════════════════════════════════════════════════════
# 4. REPORT GENERATION
# ═══════════════════════════════════════════════════════════════════════
def generate_report(parity_passed: bool) -> dict:
    all_results = []
    for section, items in RESULTS.items():
        for item in items:
            all_results.append({**item, "section": section})

    n_pass = sum(1 for r in all_results if r["passed"] is True)
    n_fail = sum(1 for r in all_results if r["passed"] is False)
    n_skipped = sum(1 for r in all_results if r["passed"] is None)
    n_total = len(all_results)
    n_applicable = n_pass + n_fail  # excludes skipped/not-installed

    report = {
        "generated_at": datetime.utcnow().isoformat(),
        "total_checks": n_total,
        "passed": n_pass,
        "failed": n_fail,
        "skipped_not_installed": n_skipped,
        "pipeline_parity_validator_passed": parity_passed,
        # A skipped/not-installed item (e.g. pyflakes missing from this
        # environment) is an environment gap, not a code defect, so it
        # does not by itself flip overall_status to FAIL -- but it is
        # never silently folded into "passed" either. See n_skipped.
        "overall_status": "PASS" if (n_fail == 0 and parity_passed) else "FAIL",
        "results_by_section": RESULTS,
    }

    json_path = os.path.join(THIS_DIR, "STAGE_V_VALIDATION_REPORT.json")
    with open(json_path, "w") as f:
        json.dump(report, f, indent=2, default=str)

    md_path = os.path.join(THIS_DIR, "STAGE_V_VALIDATION_REPORT.md")
    with open(md_path, "w") as f:
        f.write("# Stage V Validation Report\n\n")
        f.write(f"Generated: {report['generated_at']}\n\n")
        f.write(f"**Overall status: {report['overall_status']}**  \n")
        f.write(f"{n_pass}/{n_applicable} applicable checks passed "
               f"({n_skipped} skipped — tool/dependency not installed in "
               f"this environment, not counted as pass or fail). "
               f"Pipeline parity validator: "
               f"{'PASS' if parity_passed else 'FAIL'}.\n\n")
        for section, items in RESULTS.items():
            f.write(f"## {section}\n\n")
            for item in items:
                mark = "✅" if item["passed"] is True else ("⚠️" if item["passed"] is None else "❌")
                f.write(f"- {mark} **{item['name']}**"
                       + (f" — {item['detail']}" if item["detail"] else "") + "\n")
                if item.get("error"):
                    f.write(f"  ```\n  {item['error'][:500]}\n  ```\n")
            f.write("\n")

    print(f"\nReports written:\n  {json_path}\n  {md_path}")
    return report


def main():
    parser = argparse.ArgumentParser(description="Stage V validation harness")
    parser.add_argument("--quick", action="store_true",
                        help="Use a smaller synthetic dataset for the "
                             "pipeline parity ML checks (faster, less thorough)")
    parser.add_argument("--strict", action="store_true",
                        help="Release mode: any skipped/not-installed check "
                             "(e.g. pyflakes missing) makes the run FAIL "
                             "instead of being reported as a skip")
    parser.add_argument("--skip-regression", action="store_true",
                        help="Skip the per-finding regression test suite "
                             "(useful for a fast static-only check)")
    args = parser.parse_args()

    print("=" * 64)
    print("  STAGE V VALIDATION HARNESS")
    print("=" * 64)

    run_static_checks()
    if not args.skip_regression:
        run_regression_tests()

    validator = PipelineParityValidator()
    parity_passed = validator.run(quick=args.quick)

    report = generate_report(parity_passed)
    if args.strict and report["skipped_not_installed"] > 0:
        print(f"\n  STRICT MODE: {report['skipped_not_installed']} check(s) were "
              "skipped (tool/dependency not installed). Install "
              "requirements-dev.txt and re-run. Reporting FAIL.")
        report["overall_status"] = "FAIL"

    print("\n" + "=" * 64)
    print(f"  OVERALL: {report['overall_status']} "
         f"({report['passed']} passed, {report['failed']} failed, "
         f"{report['skipped_not_installed']} skipped/not-installed "
         f"— {report['total_checks']} total checks)")
    print("=" * 64)

    return 0 if report["overall_status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
