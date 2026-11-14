# QUANTEX Ultimate — Stage V Baseline

This is the current official baseline: Stage F1 (multi-symbol paper
trading) plus Stage V (validation integrity remediation). Everything
needed to run, validate, or continue developing this project is in this
package — nothing needs to be rebuilt from a prior conversation.

## Start here

1. **New to this package?** Read this file, then
   `CONTINUITY_PACKAGE/DEPLOYMENT_GUIDE.md` and `docs/INSTALLATION.md`
   (Windows setup, exact commands, safety defaults).
2. **Want to know exactly what changed and why?** `CHANGELOG_FINAL_REMEDIATION.md`,
   `CHANGELOG_RELEASE_HARDENING_P1.md` (this release's paper-only
   execution-safety fix), and `CONTINUITY_PACKAGE/DECISION_LOG.md`
   (why each non-obvious call was made).
3. **Want to verify any of this yourself rather than trust it?** Run
   `python3 stage_v_validation.py` — every check should pass (see
   `VALIDATION_REPORT.md` for the exact current count).
4. **Want the original Stage F1 multi-symbol scanner documentation**
   (how the dashboard works, the watchlist/portfolio/ranking design)?
   `docs/README_STAGE_F1.md`, `docs/INSTALLATION.md`,
   `docs/PROJECT_STRUCTURE_STAGE_F1.md`.
   Stage V did not change any of that behavior, only the correctness of
   the statistics it reports.
5. **This release is paper-trading only.** Public market data (Kraken)
   plus fully simulated execution — see "Safety defaults on first run"
   in `docs/INSTALLATION.md`, `CHANGELOG_RELEASE_HARDENING_P1.md` and
   `CHANGELOG_RC1_RECOVERY.md` and `CHANGELOG_RC2.md` for the execution-safety boundary this release enforces.

## What Stage V is

A dedicated validation-integrity remediation phase, run after an
independent audit found that several of the system's own validation
mechanisms — the tools meant to answer "is this actually working" —
had real, specific, fixable defects. Stage V's mandate was explicitly
**not** to add trading intelligence, but to make sure that whatever
edge (or lack of one) the system has can finally be measured honestly.
Ten findings, all fixed, all regression-tested, all independently
re-verifiable via `stage_v_validation.py`. See
`CHANGELOG_FINAL_REMEDIATION.md` for the full detail — the short version:

- A live arithmetic bug meant position sizing never actually responded
  to edge strength — fixed.
- Four separate classes validated a different object than the one that
  actually traded — fixed via a genuine held-out evaluation split,
  verified by Python object identity.
- The statistical significance test asked the wrong question and
  assumed independence the system's own risk manager explicitly denies
  — fixed, with a corrected primary test and reported statistical
  power.
- The Readiness Gate could approve a result that failed its own stated
  significance preference — fixed, now power-aware.
- Plus five more findings, several discovered fresh during this phase's
  own independent re-review (a thread-safety gap, a silent data-
  truncation issue, dead internal code, an unreachable documented
  feature, and a missing significance test in the experiment tracker).

## What this package deliberately did NOT do

No new prediction model, indicator, AI layer, or trading-decision logic
was added. No Stage F2 (dynamic timeframe switching) work was started.
Every change here is either a bug fix or a validation/evidence-quality
improvement — consistent with this project's own founding discipline,
repeated across every phase: engineering quality and proven trading
performance are different things, and confusing them is the risk this
whole project exists to guard against.

## File index

See `docs/PROJECT_STRUCTURE_STAGE_F1.md` for the full annotated tree,
`CONTINUITY_PACKAGE/DEPLOYMENT_GUIDE.md` for setup/run instructions,
`CONTINUITY_PACKAGE/RISK_REGISTER.md` for every tracked risk (open and
closed), and `CONTINUITY_PACKAGE/KNOWN_BUGS.md` for everything still
open and why.
