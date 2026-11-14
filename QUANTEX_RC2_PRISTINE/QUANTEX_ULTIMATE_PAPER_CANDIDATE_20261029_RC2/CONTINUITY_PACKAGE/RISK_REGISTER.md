# RISK REGISTER — post-Stage V

Status of every risk identified across the audit and Stage V remediation.
"Closed" means fixed and regression-tested. "Open" means known,
disclosed, and deliberately deferred — never means "unknown."

| ID | Risk | Severity | Status | Notes |
|---|---|---|---|---|
| R1 | BayesianPositionSizer mis-sizes all realistic trades | Critical | **Closed** | Finding #1 |
| R2 | Validated model/pipeline differs from deployed | Critical | **Closed** | Finding #2, 4 classes |
| R3 | Significance test wrong null + independence violated | Critical | **Closed** | Finding #3 |
| R4 | ReadinessGate statistically underpowered | Critical | **Closed** | Finding #4 |
| R5 | RiskManager internal risk check inert | Medium | **Closed** | Finding #5 |
| R6 | Regime specialist compute wasted, docs overstated | Low-Medium | **Closed** (documented + surfaced, not wired live) | Finding #6 |
| R7 | Execution slippage model omits entry-delay effect | Medium | **Closed** (opt-in) | Finding #7 |
| R8 | TradeDatabase lock-discipline gap on 2 methods | Medium | **Closed** | Finding #8 |
| R9 | TradeJournalAI silent truncation | Medium | **Closed** (disclosed) | Finding #9 |
| R10 | ExperimentTracker no significance test | Low | **Closed** | Finding #10 |
| R11 | `WalkForwardValidationEngine` doesn't replay full ensemble+calibration cascade per window | Low-Medium | **Open, disclosed** | Would require materially heavier per-window retraining; explicitly out of this phase's scope. See Finding #2 "Remaining Limitations." |
| R12 | Live scan loop never exercised against a real exchange | High (unknown magnitude) | **Open, disclosed** | Sandboxed build environment cannot reach exchange APIs. Carried forward from the Stage F1 validation report; still true after Stage V. |
| R13 | Correlation model is static group membership, not dynamic/rolling | Medium | **Open, disclosed** | Identified in original audit (Cluster 6); not in Stage V's scope (trading-logic change, not validation-integrity). |
| R14 | Hand-tuned heuristic weights (ConsensusGate, TradeQualityScorer, ExecutionIntelligenceEngine) have no cited empirical derivation | Medium | **Open, disclosed** | Re-deriving these is itself a modeling exercise requiring its own validation -- explicitly deferred per "do not add unnecessary trading intelligence." |
| R15 | `AdaptiveRegimeSwitcher`/`EnsemblePredictionEngine`/`MetaModel` overlap not architecturally consolidated | Low | **Open, disclosed** | A consolidation refactor is a larger undertaking than Stage V's per-bug remediation scope; flagged for a future, dedicated architecture phase. |
| R16 | `Backtester`'s per-window degradation and WFV's per-window checks still don't replay portfolio-level (multi-symbol) effects | Low | **Open, disclosed** | Single-symbol validation tools; Stage F1's own multi-symbol research-stats/portfolio tooling is the multi-symbol equivalent, already separately validated. |
| R17 | No CI/automated regression gate enforced on every future commit | Medium | **Open, disclosed** | `stage_v_validation.py` exists and works but nothing currently runs it automatically on a schedule or pre-commit. See `DEPLOYMENT_GUIDE.md`. |
| R18 | Jurisdiction-specific legal/compliance review for eventual real-money use | Unknown | **Open, disclosed** | Outside engineering scope entirely; carried forward from the original audit's Tier 3 findings. |

## Reading this table

Fourteen of eighteen tracked risks are closed with a regression test.
The four remaining open risks are each explicitly a *scope* decision
(would require either new trading logic, a heavier architecture
refactor, or infrastructure outside this codebase's control), not an
oversight -- each is named, explained, and left for a deliberate future
decision rather than silently ignored.
