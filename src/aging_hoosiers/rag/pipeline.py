"""End-to-end grounded RAG + validated Text-to-SQL assistant pipeline."""

from __future__ import annotations

import os
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from aging_hoosiers.config import DATA_INDEX, MART_DB, TRACES_PATH
from aging_hoosiers.rag.retriever import HybridRetriever, RetrievedChunk
from aging_hoosiers.rag.router import Route, classify_query
from aging_hoosiers.rag.text_to_sql import SqlExecutionResult, answer_numeric_query
from aging_hoosiers.rag.tracing import TraceRecord, log_trace


@dataclass
class Citation:
    ref: int
    kind: str  # "policy" or "sql"
    title: str
    source_url: str | None = None
    chunk_id: str | None = None
    section: str | None = None
    page: int | None = None
    sql: str | None = None
    tables: list[str] = field(default_factory=list)


@dataclass
class PipelineResponse:
    query: str
    route: Route
    answer: str
    citations: list[Citation]
    refused: bool
    sql: str | None
    sql_rows: list[dict[str, Any]]
    retrieved_chunks: list[RetrievedChunk]
    trace: TraceRecord

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "route": self.route,
            "answer": self.answer,
            "refused": self.refused,
            "citations": [asdict(c) for c in self.citations],
            "sql": self.sql,
            "sql_row_count": len(self.sql_rows),
            "trace": asdict(self.trace),
        }


REFUSAL_MESSAGE = (
    "I can only answer questions about Indiana eldercare county data (demographics, CMS care supply, "
    "BLS workforce benchmarks, and the County Care-Gap Index) and official Medicare / Indiana Medicaid "
    "PathWays & aging-resource policies. I cannot provide personal medical, clinical, legal, or estate-planning "
    "advice, or answer unrelated topics.\n\n"
    "For personal guidance, please consult a licensed healthcare clinician, an elder-law attorney, or contact:\n"
    "- Indiana 211 / Area Agencies on Aging (AAA): https://www.in.gov/fssa/ddars/bba/\n"
    "- Indiana PathWays for Aging Helpline (877-284-9294): https://www.in.gov/pathways/\n"
    "- Official Medicare Help (1-800-MEDICARE): https://www.medicare.gov/"
)


def _format_sql_summary(sql_res: SqlExecutionResult, ref_num: int) -> str:
    if not sql_res.rows:
        return f"No matching rows were returned from {', '.join(sql_res.tables_used)} [{ref_num}]."

    lines = [f"**Data Findings** (from {', '.join(sql_res.tables_used)}) [{ref_num}]:"]
    for row in sql_res.rows[:8]:
        parts = []
        for k, v in row.items():
            if v is None:
                continue
            if isinstance(v, float):
                parts.append(f"{k}={v:,.2f}".rstrip("0").rstrip("."))
            elif isinstance(v, int):
                parts.append(f"{k}={v:,}")
            else:
                parts.append(f"{k}={v}")
        lines.append("- " + " | ".join(parts))
    if sql_res.row_count > 8:
        lines.append(f"- *(showing 8 of {sql_res.row_count} rows)* [{ref_num}]")
    return "\n".join(lines)


def _extract_best_sentences(text: str, query: str, max_chars: int = 340) -> str:
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.replace("\n", " ")) if len(s.strip()) >= 25]
    if not sents:
        return text[:max_chars].strip()
    q_words = set(re.findall(r"[a-z0-9]{3,}", query.lower()))
    ranked = sorted(
        enumerate(sents),
        key=lambda pair: (len(q_words & set(re.findall(r"[a-z0-9]{3,}", pair[1].lower()))), -pair[0]),
        reverse=True,
    )
    chosen = sorted([idx for idx, _ in ranked[:2]])
    snippet = " ".join(sents[i] for i in chosen)
    return snippet[:max_chars].rstrip() + ("..." if len(snippet) > max_chars else "")


def _format_policy_summary(chunks: list[RetrievedChunk], query: str, start_ref: int) -> str:
    if not chunks:
        return "No matching policy passages were found in the verified Medicare/Indiana corpus."
    lines = ["**Policy & Coverage Evidence:**"]
    for offset, ch in enumerate(chunks[:4]):
        ref = start_ref + offset
        pg = f", p. {ch.page}" if ch.page else ""
        snippet = _extract_best_sentences(ch.text, query)
        lines.append(f"- {snippet} [{ref}] *({ch.title} — {ch.section}{pg})*")
    return "\n".join(lines)


def _llm_synthesize(
    question: str,
    sql_res: SqlExecutionResult | None,
    chunks: list[RetrievedChunk],
    citations: list[Citation],
) -> tuple[str, str, int, int, float] | None:
    xai_key = os.getenv("XAI_API_KEY")
    openai_key = os.getenv("OPENAI_API_KEY")
    if not xai_key and not openai_key:
        return None

    from openai import OpenAI

    if xai_key:
        client = OpenAI(api_key=xai_key, base_url="https://api.x.ai/v1")
        model = os.getenv("XAI_MODEL", "grok-3-mini")
        provider = f"xai:{model}"
        in_rate, out_rate = 0.30 / 1_000_000, 0.50 / 1_000_000
    else:
        client = OpenAI(api_key=openai_key)
        model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        provider = f"openai:{model}"
        in_rate, out_rate = 0.15 / 1_000_000, 0.60 / 1_000_000

    ctx_parts: list[str] = []
    for c in citations:
        if c.kind == "sql" and sql_res is not None:
            ctx_parts.append(f"[{c.ref}] SQL ({', '.join(c.tables)}): {c.sql}\nRows: {sql_res.rows[:10]}")
        elif c.kind == "policy":
            ch = next((x for x in chunks if x.chunk_id == c.chunk_id), None)
            if ch:
                ctx_parts.append(f"[{c.ref}] {ch.title} ({ch.section}): {ch.text}")

    resp = client.chat.completions.create(
        model=model,
        temperature=0.1,
        messages=[
            {
                "role": "system",
                "content": (
                    "Answer the user's question strictly from the provided numbered evidence. "
                    "Every factual claim MUST carry an inline citation like [1] or [2]. "
                    "Do not invent numbers or policy rules not present in the evidence."
                ),
            },
            {
                "role": "user",
                "content": f"Question: {question}\n\nEvidence:\n" + "\n\n".join(ctx_parts),
            },
        ],
    )
    ans = (resp.choices[0].message.content or "").strip()
    usage = resp.usage
    pt = int(usage.prompt_tokens) if usage else 0
    ct = int(usage.completion_tokens) if usage else 0
    cost = round(pt * in_rate + ct * out_rate, 6)
    return ans, provider, pt, ct, cost


class AgingHoosiersPipeline:
    def __init__(
        self,
        db_path: Path = MART_DB,
        index_dir: Path = DATA_INDEX,
        traces_path: Path = TRACES_PATH,
        use_llm: bool = True,
    ) -> None:
        self.db_path = db_path
        self.traces_path = traces_path
        self.use_llm = use_llm
        self.retriever = HybridRetriever(index_dir=index_dir)

    def ask(self, question: str, top_k: int = 5) -> PipelineResponse:
        t0 = time.perf_counter()
        decision = classify_query(question)

        if decision.route == "out_of_scope":
            latency = (time.perf_counter() - t0) * 1000.0
            trace = log_trace(
                query=question,
                route="out_of_scope",
                latency_ms=latency,
                retrieved_chunk_ids=[],
                sql=None,
                sql_row_count=0,
                citations_count=0,
                refused=True,
                provider="guardrail",
                traces_path=self.traces_path,
            )
            return PipelineResponse(
                query=question,
                route="out_of_scope",
                answer=REFUSAL_MESSAGE,
                citations=[],
                refused=True,
                sql=None,
                sql_rows=[],
                retrieved_chunks=[],
                trace=trace,
            )

        sql_res: SqlExecutionResult | None = None
        chunks: list[RetrievedChunk] = []
        citations: list[Citation] = []
        next_ref = 1
        pt_total = 0
        ct_total = 0
        cost_total = 0.0
        provider = "deterministic"

        if decision.route in ("numeric", "hybrid"):
            sql_res = answer_numeric_query(question, db_path=self.db_path, use_llm=self.use_llm)
            pt_total += sql_res.prompt_tokens
            ct_total += sql_res.completion_tokens
            cost_total += sql_res.estimated_cost_usd
            provider = sql_res.provider
            citations.append(
                Citation(
                    ref=next_ref,
                    kind="sql",
                    title=f"DuckDB Care-Gap Mart ({', '.join(sql_res.tables_used)})",
                    sql=sql_res.sql,
                    tables=sql_res.tables_used,
                )
            )
            next_ref += 1

        if decision.route in ("policy", "hybrid"):
            chunks = self.retriever.search(question, top_k=top_k)
            for ch in chunks[:4]:
                citations.append(
                    Citation(
                        ref=next_ref,
                        kind="policy",
                        title=ch.title,
                        source_url=ch.source_url,
                        chunk_id=ch.chunk_id,
                        section=ch.section,
                        page=ch.page,
                    )
                )
                next_ref += 1

        # Synthesize grounded response (LLM if key available, else deterministic grounded synthesis)
        answer: str | None = None
        if self.use_llm:
            try:
                llm_syn = _llm_synthesize(question, sql_res, chunks, citations)
                if llm_syn is not None:
                    answer, syn_provider, pt, ct, cost = llm_syn
                    provider = syn_provider
                    pt_total += pt
                    ct_total += ct
                    cost_total += cost
            except Exception:
                answer = None

        if answer is None:
            parts: list[str] = []
            if sql_res is not None:
                parts.append(_format_sql_summary(sql_res, ref_num=1))
            if chunks:
                policy_start = 2 if sql_res is not None else 1
                parts.append(_format_policy_summary(chunks, question, start_ref=policy_start))
            answer = "\n\n".join(parts)

        latency = (time.perf_counter() - t0) * 1000.0
        trace = log_trace(
            query=question,
            route=decision.route,
            latency_ms=latency,
            retrieved_chunk_ids=[c.chunk_id for c in chunks],
            sql=sql_res.sql if sql_res else None,
            sql_row_count=sql_res.row_count if sql_res else 0,
            citations_count=len(citations),
            refused=False,
            provider=provider,
            prompt_tokens=pt_total,
            completion_tokens=ct_total,
            estimated_cost_usd=cost_total,
            traces_path=self.traces_path,
        )

        return PipelineResponse(
            query=question,
            route=decision.route,
            answer=answer,
            citations=citations,
            refused=False,
            sql=sql_res.sql if sql_res else None,
            sql_rows=sql_res.rows if sql_res else [],
            retrieved_chunks=chunks,
            trace=trace,
        )
