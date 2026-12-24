"""CLI entrypoint for the Aging Hoosiers RAG + Text-to-SQL assistant."""

from __future__ import annotations

import argparse
import json

from aging_hoosiers.rag.pipeline import AgingHoosiersPipeline


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m aging_hoosiers.rag.cli",
        description="Ask questions about Indiana eldercare data and Medicare/PathWays policy.",
    )
    parser.add_argument("question", help="User question to answer")
    parser.add_argument("--top-k", type=int, default=5, help="Number of policy chunks to retrieve")
    parser.add_argument("--no-llm", action="store_true", help="Force deterministic offline mode")
    parser.add_argument("--json", dest="as_json", action="store_true", help="Output structured JSON")
    args = parser.parse_args(argv)

    pipeline = AgingHoosiersPipeline(use_llm=not args.no_llm)
    resp = pipeline.ask(args.question, top_k=args.top_k)

    if args.as_json:
        print(json.dumps(resp.to_dict(), indent=2, default=str))
        return 0

    print(f"Route: {resp.route} | Latency: {resp.trace.latency_ms:.1f} ms | Provider: {resp.trace.provider}")
    print("-" * 78)
    print(resp.answer)
    if resp.citations:
        print("\nCitations:")
        for c in resp.citations:
            if c.kind == "sql":
                print(f"  [{c.ref}] {c.title}")
                print(f"      SQL: {c.sql}")
            else:
                pg = f", p. {c.page}" if c.page else ""
                print(f"  [{c.ref}] {c.title} — {c.section}{pg} ({c.chunk_id})")
                print(f"      URL: {c.source_url}")
    print(f"\nTrace logged: {resp.trace.trace_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
