# DECISION LOG — Stage V

Architecturally significant decisions made during Stage V, with the
reasoning, so a future maintainer doesn't have to reverse-engineer why.

---

**D1. Fix arithmetic in place rather than rewrite BayesianPositionSizer.**
The Beta-posterior/blending/quarter-Kelly logic upstream of the buggy
line was already correct. Rewriting risked introducing new, unvalidated
behavior in code that didn't need it. Minimal, surgical fix; maximal
test coverage on the fixed line specifically.

**D2. Reserve a genuine holdout split rather than patch the reported
metric.** An earlier option considered was leaving training as-is and
just relabeling `overall_accuracy` more honestly. Rejected: that would
disclose the problem without fixing it. A real holdout, scored against
the literal deployed object (verified via Python object identity, not
inferred), is the only fix that makes the reported number true.

**D3. `WalkForwardValidationEngine` reuses `build_primary_estimators()`
instead of replaying the full deployed pipeline per window.** Full
replay (ensemble blend + calibration + all override gates, retrained
per window) would be materially heavier and slower than this phase's
scope. Architecture parity (same XGBoost hyperparameters) closes the
single largest source of mismatch at a fraction of the engineering and
runtime cost. Documented explicitly as a partial fix, not oversold as
complete — see Finding #2's "Remaining Limitations."

**D4. Primary significance test changed from win-rate-vs-50% to
expectancy-vs-breakeven, with the original kept as a labelled
secondary.** Considered removing the win-rate test entirely. Kept it
because it's a familiar number worth showing alongside the corrected
one, and because an operator with intuition trained on the old number
can now see both, and see the primary one is more conservative.

**D5. ReadinessGate keeps `MIN_TRADES=300` as a floor, not the gate
itself.** Considered removing the trade-count check entirely in favor
of the power-aware significance test alone. Kept the floor because a
significance test on fewer than ~30-50 trades is not meaningful
regardless of its p-value — 300 is a reasonable "don't even try to
compute statistics before this" gate, distinct from "this many trades
proves readiness," which is now the significance test's job alone.

**D6. AdaptiveRegimeSwitcher's specialist prediction is surfaced, not
wired into the live decision.** This was the single most tempting "fix"
to over-reach on — wiring it in would have been a satisfying, complete-
feeling resolution to Finding #6. Explicitly rejected per this phase's
"do not add unnecessary trading intelligence" instruction: doing so
would be new, statistically unvalidated trading logic dressed as a bug
fix. The shadow-prediction field exists specifically so this can be a
future, deliberate, evidence-driven decision instead.

**D7. ExecutionSimulator's entry-delay fix is config-gated, default
off.** A real sleep+refetch adds wall-clock latency to every trade,
which interacts with Stage F1's chdir/lock architecture (holds the lock
for the sleep duration). Rather than silently change scanner
performance characteristics for every existing deployment, the more
realistic slippage model is opt-in.

**D8. TradeJournalAI's limits were raised, not removed.** An unbounded
list is a real, if slow, memory-growth risk for an always-on process.
The actual fix for "silent truncation" is disclosure
(`truncation_status()` / `data_lineage` in every report), not an
attempt to make truncation impossible — that would just move the
silent-failure point further out rather than removing it.

**D9. `two_sample_significance()`/`normal_cdf()` extracted to module
level rather than duplicated into ExperimentTracker.** Direct
application of the project's own "extend, never duplicate" standard —
`InstitutionalAnalyticsDashboard` already had a correct, tested
significance-testing pattern; ExperimentTracker needed the same
capability, not a second implementation of it.

**D10. No consolidation of MetaModel / EnsemblePredictionEngine /
AdaptiveRegimeSwitcher into a single prediction path.** Identified in
the original audit as real architectural redundancy. Explicitly left
open (see `RISK_REGISTER.md` R15) — consolidating three live prediction
systems is a structural change with its own significant validation
burden, outside a phase whose mandate was fixing validation, not
redesigning what gets validated.

**D11. Full ZIP delivery includes `stage_v_validation.py` as a
standing, reusable tool, not a one-time script.** It's checked into the
project root specifically so "did Stage V's fixes hold" has a durable,
rerunnable answer after every future code change, not just a historical
transcript claim.
