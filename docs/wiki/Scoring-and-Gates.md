# [Scoring and Gates]

All values below are from `src/spec1_core/config/calibration.py` and
`src/spec1_core/signal/scorer.py`. Changing them is an operator decision.

## [The Four Gates]

An item becomes an `Opportunity` only if it passes all four. `evaluate_gates()` is
deterministic and logs every value, threshold and result for passed and blocked items alike.

| Gate | Score | Threshold | Passes when |
|------|-------|-----------|-------------|
| Credibility | source weight (unlisted 0.60) | 0.65 | source is in `SOURCE_CREDIBILITY` with weight ≥ 0.65 |
| Volume | word-count tier | 0.30 | ≥ 30 words |
| Velocity | recency | 0.50 | published within 72 hours |
| Novelty | count of novelty-term hits | 1 | at least one hit |

**Volume tiers:** ≥500 words 1.0 · ≥200 0.75 · ≥80 0.50 · ≥30 0.30 · else 0.10.

**Velocity:** a producer-set `velocity` wins; otherwise by age: <6 h 1.0 · <24 h 0.75 ·
<72 h 0.50 · <168 h 0.25 · older 0.10. Failure-first: an item flagged date-missing, or with an
unparseable date, scores 0.0 and is blocked.

**Novelty:** word-boundary matching of `NOVELTY_TERMS` against normalized text and keywords.
0 hits → 0.0 · 1 → 0.40 · 2–3 → 0.65 · 4+ → 0.85 + 0.03 per extra hit (max 1.0). The gate
uses the hit count; the composite uses the score.

## [Composite and Priority]

```
composite = 0.30·credibility + 0.20·volume + 0.20·velocity + 0.30·novelty_score
```

Priority: ≥0.75 `ELEVATED` · ≥0.55 `STANDARD` · else `MONITOR`.

## [Record Confidence]

`intelligence.analyzer.analyze()`:

```
confidence = 0.50·outcome_confidence + 0.25·source_weight
           + 0.15·analyst_weight + 0.10·classification_weight     (capped at 0.99)
```

Classification weights: CORROBORATED 1.0 · ESCALATE 0.85 · INVESTIGATE 0.70 · MONITOR 0.55 ·
CONFLICTED 0.35 · ARCHIVE 0.15. Analyst weights come from `ANALYST_WEIGHTS` (named reporters,
0.85–0.92); unknown analysts get 0.60.

## [Tier 3 Rules]

`spec1_core.llm.tier3_rules.score()`: the no-model classifier used in triage and as the last
fallback. Two or more threat keywords → `THREAT` → ESCALATE (confidence 0.45 + 0.05 each,
max 0.75). One threat or two-plus anomaly keywords → `ANOMALY` → INVESTIGATE (max 0.60).
Otherwise `CLEAR` → MONITOR at 0.20. Records from this path are `rule_based`.

## [Exceptions]

- Research Mode does not run the gates.
- The Legislative Desk evaluates and stores them (`bypassed: true`) but does not enforce them.
- `ARCHIVE_THRESHOLD` (0.40) is defined but not read anywhere outside the config file.
