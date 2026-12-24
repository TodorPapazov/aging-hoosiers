"""Structured JSONL observability tracing for every RAG / Text-to-SQL request."""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from aging_hoosiers.config import TRACES_PATH


@dataclass
class TraceRecord:
    trace_id: str
    timestamp: str
    query: str
    route: str
    latency_ms: float
    retrieved_chunk_ids: list[str]
    sql: str | None
    sql_row_count: int
    citations_count: int
    refused: bool
    provider: str
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: float


def log_trace(
    *,
    query: str,
    route: str,
    latency_ms: float,
    retrieved_chunk_ids: list[str],
    sql: str | None,
    sql_row_count: int,
    citations_count: int,
    refused: bool,
    provider: str,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    estimated_cost_usd: float = 0.0,
    traces_path: Path = TRACES_PATH,
) -> TraceRecord:
    rec = TraceRecord(
        trace_id=str(uuid.uuid4()),
        timestamp=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        query=query,
        route=route,
        latency_ms=round(latency_ms, 2),
        retrieved_chunk_ids=retrieved_chunk_ids,
        sql=sql,
        sql_row_count=sql_row_count,
        citations_count=citations_count,
        refused=refused,
        provider=provider,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        estimated_cost_usd=round(estimated_cost_usd, 6),
    )
    traces_path.parent.mkdir(parents=True, exist_ok=True)
    with traces_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(asdict(rec)) + "\n")
    return rec
