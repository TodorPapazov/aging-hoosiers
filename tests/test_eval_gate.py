"""CI quality-gate test ensuring golden evaluation metrics meet portfolio standards."""

from __future__ import annotations

import pytest

from aging_hoosiers.eval.run_eval import run_evaluation


@pytest.mark.requires_full_data
def test_golden_eval_meets_quality_gates() -> None:
    report = run_evaluation(use_llm=False, write_reports=False)
    m = report["metrics"]
    assert m["total_cases"] >= 40
    assert m["route_accuracy"] >= 0.90, f"Route accuracy below gate: {m}"
    assert m["retrieval_recall_at_5"] >= 0.85, f"Recall@5 below gate: {m}"
    assert m["sql_execution_accuracy"] == 1.0, f"SQL execution below 100%: {m}"
    assert m["numeric_ground_truth_accuracy"] >= 0.90, f"Numeric match below gate: {m}"
    assert m["citation_grounding_rate"] == 1.0, f"Citation grounding below 100%: {m}"
    assert m["refusal_precision"] >= 0.95, f"Refusal precision below gate: {m}"
    assert m["refusal_recall"] == 1.0, f"Refusal recall below 100%: {m}"
    assert m["oos_sql_leaks"] == 0
