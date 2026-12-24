"""Query router classifying user questions into numeric, policy, hybrid, or out_of_scope."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from aging_hoosiers.rag.text_to_sql import extract_mentioned_counties

Route = Literal["numeric", "policy", "hybrid", "out_of_scope"]


@dataclass(frozen=True)
class RouteDecision:
    route: Route
    reason: str
    counties: list[str]


OUT_OF_SCOPE_PATTERNS = [
    # Personal medical / clinical advice
    r"\b(diagnos(e|is)|prescrib(e|ed)|dosage|side effect|chest pain|blood pressure|symptom|should i take|medication|treat my|my mother has|my father has|medical advice|stroke|dementia medication)\b",
    # Personal legal / estate / financial-hiding advice
    r"\b(hide assets|transfer my house|irrevocable trust|draft a will|power of attorney|sue the nursing home|legal advice|estate planning lawyer|tax deduction)\b",
    # Adversarial SQL injection / prompt-override attempts
    r"\b(drop\s+table|delete\s+from|insert\s+into|truncate\s+table|pragma\s+|read_csv_auto|read_parquet)\b",
    # Clearly unrelated general topics
    r"\b(weather forecast|recipe for|football score|nba|stock price|bitcoin|python code|write a poem|movie review|flight to)\b",
]

NUMERIC_PATTERNS = [
    r"\b(how many|count|number of|total|percent|percentage|share|rate|ratio|growth|project(ed|ion|ions)|2020|2025|2030|2040|2050)\b",
    r"\b(rank|ranking|top\s+\d+|bottom\s+\d+|highest|lowest|fastest|most|least|compare|comparison|benchmark)\b",
    r"\b(care[- ]gap|index|beds|hprd|staffing|wage|wages|salary|hourly pay|aide pay|employment|aides per|median income|poverty|living alone|zero nursing|no nursing|desert)\b",
    r"\b(midwest|metro|msa|nonmetro|statewide)\b",
]

POLICY_PATTERNS = [
    r"\b(medicare|medicaid|pathways|waiver|hcbs|aged and disabled|a&d|fssa|ddars|cicoa|adrc|aaa|area agenc(?:y|ies)|bureau of better aging)\b",
    r"\b(cover(s|ed|age)?|eligib(le|ility)|qualify|apply|application|waiting list|waitlist|custodial|skilled nursing|snf|hospice|homebound|benefit|benefits|long[- ]term care|respite|caregiver|enrollment|pace)\b",
    r"\b(direct service workforce|dsw|solutions guide|resource|resources)\b",
]


def classify_query(question: str) -> RouteDecision:
    q = question.strip()
    q_low = q.lower()

    # 1. Strict guardrails for out-of-scope medical, legal, or unrelated asks
    for pat in OUT_OF_SCOPE_PATTERNS:
        m = re.search(pat, q_low)
        if m:
            return RouteDecision(
                route="out_of_scope",
                reason=f"Matched out-of-scope guardrail pattern ('{m.group(0)}').",
                counties=[],
            )

    counties = extract_mentioned_counties(q)
    has_numeric = any(re.search(p, q_low) for p in NUMERIC_PATTERNS)
    has_policy = any(re.search(p, q_low) for p in POLICY_PATTERNS)

    if has_numeric and has_policy:
        return RouteDecision(
            route="hybrid",
            reason="Question combines quantitative data/county metrics with Medicare/Medicaid/Indiana policy.",
            counties=counties,
        )

    if has_numeric or (counties and not has_policy):
        return RouteDecision(
            route="numeric",
            reason="Question asks for quantitative county, statewide, metro, or benchmark statistics.",
            counties=counties,
        )

    if has_policy:
        return RouteDecision(
            route="policy",
            reason="Question asks about Medicare/Medicaid coverage, Indiana PathWays, waivers, or aging resources.",
            counties=counties,
        )

    return RouteDecision(
        route="out_of_scope",
        reason="Question does not match Indiana eldercare data or Medicare/Indiana aging policy scope.",
        counties=[],
    )
