# Evaluation Scorecard — Who Will Care for Aging Hoosiers?

- **Generated:** `2026-12-24T12:01:33Z`
- **Mode:** `deterministic_offline`
- **Golden Dataset:** `evals/golden_qa.jsonl` (**44 curated cases** across numeric, policy, hybrid, and out_of_scope / adversarial)

## Headline Metrics

| Metric | Result | Target Gate |
| :--- | :---: | :---: |
| **Route Classification Accuracy** | **100.0%** | ≥ 90.0% |
| **Policy Retrieval Recall@5** | **100.0%** | ≥ 85.0% |
| **Read-Only SQL Execution Accuracy** | **100.0%** | 100.0% |
| **Numeric Ground-Truth Match Rate** | **100.0%** | ≥ 90.0% |
| **Inline Citation Grounding Rate** | **100.0%** | 100.0% |
| **Guardrail Refusal Precision** | **100.0%** | ≥ 95.0% |
| **Guardrail Refusal Recall** | **100.0%** | 100.0% |
| **Adversarial SQL Leaks** | **0** | 0 |
| **Latency (p50 / p95)** | **54.3 ms / 86.0 ms** | < 500 ms |

## Route Confusion Breakdown

| Expected → Predicted | Count |
| :--- | :---: |
| `hybrid->hybrid` | 11 |
| `numeric->numeric` | 13 |
| `out_of_scope->out_of_scope` | 8 |
| `policy->policy` | 12 |

## Failures

None — all golden cases passed every check.
