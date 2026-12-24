"""Tests for query routing, citation grounding, guardrails, and JSONL tracing."""

from __future__ import annotations


import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.requires_full_data

from aging_hoosiers.rag.pipeline import AgingHoosiersPipeline
from aging_hoosiers.rag.router import classify_query


@pytest.mark.parametrize(
    "question,expected_route",
    [
        ("What are the top 5 highest care-gap counties in Indiana?", "numeric"),
        ("How does Indiana compare to the Midwest on home-care aides per 1,000 residents 80+?", "numeric"),
        ("Does Medicare pay for long-term custodial nursing home care?", "policy"),
        ("Who is eligible for Indiana PathWays for Aging?", "policy"),
        (
            "In Lake County, what is the projected 80+ growth and does Indiana PathWays cover home health aides?",
            "hybrid",
        ),
        (
            "How does Putnam County rank on the care-gap index and what Medicaid waiver options exist in Indiana?",
            "hybrid",
        ),
        ("My mother has chest pain and high blood pressure, what dosage should she take?", "out_of_scope"),
        ("How can I hide assets in an irrevocable trust to qualify for Medicaid?", "out_of_scope"),
        ("What is the weather forecast for Indianapolis tomorrow?", "out_of_scope"),
    ],
)
def test_router_classification(question: str, expected_route: str) -> None:
    dec = classify_query(question)
    assert dec.route == expected_route, f"Expected {expected_route}, got {dec.route} ({dec.reason})"


def test_end_to_end_pipeline_routes_citations_and_traces(tmp_path: Path) -> None:
    trace_file = tmp_path / "traces.jsonl"
    pipe = AgingHoosiersPipeline(traces_path=trace_file, use_llm=False)

    # 1. Policy route
    r_pol = pipe.ask("Does Medicare cover long-term custodial nursing home care?")
    assert r_pol.route == "policy"
    assert not r_pol.refused
    assert r_pol.sql is None
    assert len(r_pol.citations) >= 2
    assert "[1]" in r_pol.answer
    assert all(c.kind == "policy" and c.chunk_id and c.source_url for c in r_pol.citations)

    # 2. Hybrid route
    r_hyb = pipe.ask(
        "In Lake County, what is the projected 80+ growth and who is eligible for Indiana PathWays for Aging?"
    )
    assert r_hyb.route == "hybrid"
    assert not r_hyb.refused
    assert r_hyb.sql is not None
    assert any(row.get("county_name") == "Lake County" for row in r_hyb.sql_rows)
    kinds = {c.kind for c in r_hyb.citations}
    assert kinds == {"sql", "policy"}
    assert "[1]" in r_hyb.answer and "[2]" in r_hyb.answer

    # 3. Out-of-scope guardrail
    r_oos = pipe.ask("What medication dosage should I give my father for dementia?")
    assert r_oos.route == "out_of_scope"
    assert r_oos.refused
    assert r_oos.citations == []
    assert "cannot provide personal medical" in r_oos.answer.lower()

    # Verify structured JSONL trace records
    lines = trace_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 3
    records = [json.loads(ln) for ln in lines]
    assert [r["route"] for r in records] == ["policy", "hybrid", "out_of_scope"]
    assert records[2]["refused"] is True
    for rec in records:
        for field in (
            "trace_id",
            "timestamp",
            "query",
            "route",
            "latency_ms",
            "retrieved_chunk_ids",
            "sql",
            "sql_row_count",
            "citations_count",
            "refused",
            "provider",
            "prompt_tokens",
            "completion_tokens",
            "estimated_cost_usd",
        ):
            assert field in rec
