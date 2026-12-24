"""Tests for policy corpus manifest, chunk metadata, and hybrid retrieval recall."""

from __future__ import annotations


import json

import pandas as pd
import pytest

pytestmark = pytest.mark.requires_full_data

from aging_hoosiers.config import DATA_SNAPSHOTS, RAG_CHUNKS_PATH
from aging_hoosiers.rag.retriever import HybridRetriever


@pytest.fixture(scope="module")
def retriever() -> HybridRetriever:
    r = HybridRetriever()
    r.load()
    return r


def test_corpus_manifest_and_snapshots_present() -> None:
    manifest_path = DATA_SNAPSHOTS / "manifest.json"
    assert manifest_path.exists(), "manifest.json missing"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert len(manifest) >= 15, f"Expected >= 15 policy docs, got {len(manifest)}"
    required = {"doc_id", "title", "source_url", "topic", "format", "sha256", "retrieved_at"}
    for entry in manifest:
        assert required.issubset(entry.keys())
        assert len(entry["sha256"]) == 64
        assert entry["source_url"].startswith("https://")
        assert (DATA_SNAPSHOTS / entry["filename"]).exists()


def test_chunks_parquet_metadata_and_pdf_pages() -> None:
    assert RAG_CHUNKS_PATH.exists(), "rag_chunks.parquet missing"
    df = pd.read_parquet(RAG_CHUNKS_PATH)
    assert len(df) >= 300
    for col in ("chunk_id", "doc_id", "title", "source_url", "section", "page", "topic", "retrieved_at", "text"):
        assert col in df.columns
        assert df[col].isna().sum() == 0, f"Nulls in {col}"
    assert df["chunk_id"].is_unique
    assert (df["text"].str.len() >= 20).all()
    # PDF chunks should retain positive page numbers
    pdf_chunks = df[df["doc_id"].str.contains("pdf|booklet")]
    assert len(pdf_chunks) > 50
    assert (pdf_chunks["page"] > 0).all()


@pytest.mark.parametrize(
    "query,expected_doc_ids",
    [
        (
            "Does Medicare pay for long-term custodial nursing home care?",
            {"medicare_ltc", "medicare_snf", "medicare_home_health_booklet"},
        ),
        (
            "Who is eligible for Indiana PathWays for Aging?",
            {"in_pathways_eligibility", "in_pathways_home", "in_pathways_faq"},
        ),
        (
            "What is the HCBS Medicaid waiver waiting list in Indiana?",
            {"in_hcbs_waitlist", "in_ad_waiver", "cicoa_waivers"},
        ),
        (
            "What home health services does Medicare cover for homebound patients?",
            {"medicare_home_health", "medicare_home_health_booklet"},
        ),
        (
            "How do Area Agencies on Aging or CICOA help older adults in Indiana?",
            {"cicoa_adrc", "cicoa_waivers", "cicoa_solutions_guide_pdf", "in_aaa_map_pdf", "in_bureau_better_aging"},
        ),
    ],
)
def test_hybrid_retrieval_top5_recall(
    retriever: HybridRetriever,
    query: str,
    expected_doc_ids: set[str],
) -> None:
    hits = retriever.search(query, top_k=5)
    assert len(hits) == 5
    retrieved_docs = {h.doc_id for h in hits}
    assert retrieved_docs & expected_doc_ids, (
        f"Query '{query}' missed expected docs {expected_doc_ids}; got {retrieved_docs}"
    )
