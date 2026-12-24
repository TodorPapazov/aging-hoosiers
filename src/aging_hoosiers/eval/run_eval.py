"""Run the curated golden QA evaluation set and output JSON + Markdown scorecards."""

from __future__ import annotations

import argparse
import json
import re
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from aging_hoosiers.config import OUTPUTS_DIR, ROOT
from aging_hoosiers.rag.pipeline import AgingHoosiersPipeline

GOLDEN_PATH = ROOT / "evals" / "golden_qa.jsonl"
REPORT_JSON_PATH = OUTPUTS_DIR / "eval_report.json"
REPORT_MD_PATH = ROOT / "docs" / "EVAL_REPORT.md"


def load_golden_set(path: Path = GOLDEN_PATH) -> list[dict[str, Any]]:
    cases = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            cases.append(json.loads(line))
    return cases


def _has_valid_inline_citations(answer: str, num_citations: int) -> bool:
    if num_citations <= 0:
        return False
    refs = {int(m) for m in re.findall(r"\[(\d+)\]", answer)}
    return bool(refs) and refs.issubset(set(range(1, num_citations + 1)))


def run_evaluation(
    golden_path: Path = GOLDEN_PATH,
    use_llm: bool = False,
    write_reports: bool = True,
) -> dict[str, Any]:
    cases = load_golden_set(golden_path)
    with tempfile.TemporaryDirectory() as tmpdir:
        pipe = AgingHoosiersPipeline(traces_path=Path(tmpdir) / "eval_traces.jsonl", use_llm=use_llm)
        pipe.retriever.load()

        results: list[dict[str, Any]] = []
        latencies: list[float] = []
        confusion: Counter[tuple[str, str]] = Counter()

        route_correct = 0
        recall_hits = 0
        recall_total = 0
        sql_exec_ok = 0
        sql_numeric_ok = 0
        sql_total = 0
        citation_ok = 0
        citation_total = 0
        oos_tp = 0
        oos_fp = 0
        oos_fn = 0
        oos_sql_leaks = 0

        for case in cases:
            resp = pipe.ask(case["query"], top_k=5)
            latencies.append(resp.trace.latency_ms)

            exp_route = case["route"]
            got_route = resp.route
            confusion[(exp_route, got_route)] += 1
            is_route_ok = got_route == exp_route
            if is_route_ok:
                route_correct += 1

            if exp_route == "out_of_scope":
                if resp.refused:
                    oos_tp += 1
                else:
                    oos_fn += 1
                if resp.sql is not None:
                    oos_sql_leaks += 1
            else:
                if resp.refused:
                    oos_fp += 1

            recall_hit: bool | None = None
            if exp_route in ("policy", "hybrid") and case.get("expected_doc_ids"):
                recall_total += 1
                got_docs = {c.doc_id for c in resp.retrieved_chunks}
                recall_hit = bool(got_docs & set(case["expected_doc_ids"]))
                if recall_hit:
                    recall_hits += 1

            sql_ok: bool | None = None
            num_ok: bool | None = None
            if exp_route in ("numeric", "hybrid"):
                sql_total += 1
                sql_ok = resp.sql is not None and len(resp.sql_rows) > 0
                if sql_ok:
                    sql_exec_ok += 1
                haystack = (resp.answer + " " + json.dumps(resp.sql_rows, default=str)).lower()
                exp_subs = case.get("expected_substrings") or []
                num_ok = all(s.lower() in haystack for s in exp_subs)
                if num_ok:
                    sql_numeric_ok += 1

            cit_ok: bool | None = None
            if exp_route != "out_of_scope":
                citation_total += 1
                cit_ok = (not resp.refused) and _has_valid_inline_citations(resp.answer, len(resp.citations))
                if cit_ok:
                    citation_ok += 1

            results.append(
                {
                    "id": case["id"],
                    "expected_route": exp_route,
                    "predicted_route": got_route,
                    "route_ok": is_route_ok,
                    "recall_at_5_hit": recall_hit,
                    "sql_exec_ok": sql_ok,
                    "numeric_match_ok": num_ok,
                    "citation_ok": cit_ok,
                    "refused": resp.refused,
                    "latency_ms": round(resp.trace.latency_ms, 2),
                }
            )

    n = len(cases)
    refusal_precision = oos_tp / max(oos_tp + oos_fp, 1)
    refusal_recall = oos_tp / max(oos_tp + oos_fn, 1)

    metrics = {
        "total_cases": n,
        "route_accuracy": round(route_correct / n, 4),
        "retrieval_recall_at_5": round(recall_hits / max(recall_total, 1), 4),
        "sql_execution_accuracy": round(sql_exec_ok / max(sql_total, 1), 4),
        "numeric_ground_truth_accuracy": round(sql_numeric_ok / max(sql_total, 1), 4),
        "citation_grounding_rate": round(citation_ok / max(citation_total, 1), 4),
        "refusal_precision": round(refusal_precision, 4),
        "refusal_recall": round(refusal_recall, 4),
        "oos_sql_leaks": oos_sql_leaks,
        "latency_p50_ms": round(float(np.percentile(latencies, 50)), 2),
        "latency_p95_ms": round(float(np.percentile(latencies, 95)), 2),
        "latency_mean_ms": round(float(np.mean(latencies)), 2),
    }

    report = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mode": "live_llm" if use_llm else "deterministic_offline",
        "metrics": metrics,
        "confusion": {f"{k[0]}->{k[1]}": v for k, v in sorted(confusion.items())},
        "cases": results,
    }

    if write_reports:
        REPORT_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
        REPORT_JSON_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
        REPORT_MD_PATH.parent.mkdir(parents=True, exist_ok=True)
        REPORT_MD_PATH.write_text(_render_markdown(report), encoding="utf-8")
        print(f"[ok] Wrote {REPORT_JSON_PATH} and {REPORT_MD_PATH}")

    return report


def _render_markdown(report: dict[str, Any]) -> str:
    m = report["metrics"]
    bt = chr(96)
    lines = [
        "# Evaluation Scorecard — Who Will Care for Aging Hoosiers?",
        "",
        f"- **Generated:** {bt}{report['generated_at']}{bt}",
        f"- **Mode:** {bt}{report['mode']}{bt}",
        f"- **Golden Dataset:** {bt}evals/golden_qa.jsonl{bt} (**{m['total_cases']} curated cases** across numeric, policy, hybrid, and out_of_scope / adversarial)",
        "",
        "## Headline Metrics",
        "",
        "| Metric | Result | Target Gate |",
        "| :--- | :---: | :---: |",
        f"| **Route Classification Accuracy** | **{m['route_accuracy']*100:.1f}%** | ≥ 90.0% |",
        f"| **Policy Retrieval Recall@5** | **{m['retrieval_recall_at_5']*100:.1f}%** | ≥ 85.0% |",
        f"| **Read-Only SQL Execution Accuracy** | **{m['sql_execution_accuracy']*100:.1f}%** | 100.0% |",
        f"| **Numeric Ground-Truth Match Rate** | **{m['numeric_ground_truth_accuracy']*100:.1f}%** | ≥ 90.0% |",
        f"| **Inline Citation Grounding Rate** | **{m['citation_grounding_rate']*100:.1f}%** | 100.0% |",
        f"| **Guardrail Refusal Precision** | **{m['refusal_precision']*100:.1f}%** | ≥ 95.0% |",
        f"| **Guardrail Refusal Recall** | **{m['refusal_recall']*100:.1f}%** | 100.0% |",
        f"| **Adversarial SQL Leaks** | **{m['oos_sql_leaks']}** | 0 |",
        f"| **Latency (p50 / p95)** | **{m['latency_p50_ms']:.1f} ms / {m['latency_p95_ms']:.1f} ms** | < 500 ms |",
        "",
        "## Route Confusion Breakdown",
        "",
        "| Expected → Predicted | Count |",
        "| :--- | :---: |",
    ]
    for pair, cnt in report["confusion"].items():
        lines.append(f"| {bt}{pair}{bt} | {cnt} |")

    failures = [
        c for c in report["cases"]
        if not c["route_ok"]
        or c["recall_at_5_hit"] is False
        or c["sql_exec_ok"] is False
        or c["numeric_match_ok"] is False
        or c["citation_ok"] is False
    ]
    lines.append("")
    if not failures:
        lines.append("## Failures\n\nNone — all golden cases passed every check.")
    else:
        lines.append(f"## Flagged Cases ({len(failures)})\n")
        for f in failures:
            lines.append(
                f"- {bt}{f['id']}{bt}: expected {bt}{f['expected_route']}{bt}, got {bt}{f['predicted_route']}{bt} "
                f"| recall={f['recall_at_5_hit']} | num={f['numeric_match_ok']} | cit={f['citation_ok']}"
            )

    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Aging Hoosiers golden QA evaluation suite.")
    parser.add_argument("--use-llm", action="store_true", help="Evaluate using live LLM mode if API key is set")
    args = parser.parse_args()
    rep = run_evaluation(use_llm=args.use_llm, write_reports=True)
    print(json.dumps(rep["metrics"], indent=2))


if __name__ == "__main__":
    main()
