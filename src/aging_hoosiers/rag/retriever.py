"""CPU-friendly Hybrid Retriever: BM25 + ONNX Dense Embeddings (fastembed) fused with RRF."""

from __future__ import annotations

import pickle
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from fastembed import TextEmbedding
from rank_bm25 import BM25Okapi

from aging_hoosiers.config import DATA_INDEX, RAG_CHUNKS_PATH

EMBED_MODEL_NAME = "BAAI/bge-small-en-v1.5"
STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does", "for",
    "from", "how", "i", "in", "is", "it", "of", "on", "or", "that", "the", "this",
    "to", "was", "what", "when", "where", "which", "who", "will", "with", "would",
}


def tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)?", text.lower())
    return [t for t in tokens if len(t) > 1 and t not in STOPWORDS]


@dataclass
class RetrievedChunk:
    chunk_id: str
    doc_id: str
    title: str
    source_url: str
    section: str
    page: int | None
    topic: str
    text: str
    score: float
    bm25_rank: int | None
    dense_rank: int | None


class HybridRetriever:
    def __init__(self, index_dir: Path = DATA_INDEX) -> None:
        self.index_dir = index_dir
        self._bm25: BM25Okapi | None = None
        self._embeddings: np.ndarray | None = None
        self._chunks: pd.DataFrame | None = None
        self._embedder: TextEmbedding | None = None

    def _get_embedder(self) -> TextEmbedding:
        if self._embedder is None:
            self._embedder = TextEmbedding(model_name=EMBED_MODEL_NAME)
        return self._embedder

    def build_index(self, chunks_path: Path = RAG_CHUNKS_PATH) -> None:
        df = pd.read_parquet(chunks_path).reset_index(drop=True)
        self.index_dir.mkdir(parents=True, exist_ok=True)

        # 1. BM25 lexical index over title + section + text
        corpus_texts = [
            f"{r.title} {r.section} {r.text}" for r in df.itertuples(index=False)
        ]
        tokenized = [tokenize(t) for t in corpus_texts]
        bm25 = BM25Okapi(tokenized)
        with (self.index_dir / "bm25.pkl").open("wb") as f:
            pickle.dump(bm25, f)

        # 2. Dense ONNX embeddings (L2-normalized float32)
        embedder = self._get_embedder()
        vecs = np.vstack(list(embedder.embed(corpus_texts))).astype(np.float32)
        norms = np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-12
        vecs = vecs / norms
        np.save(self.index_dir / "embeddings.npy", vecs)

        # 3. Metadata store
        df.to_parquet(self.index_dir / "chunks_meta.parquet", index=False)

        self._bm25 = bm25
        self._embeddings = vecs
        self._chunks = df
        print(
            f"[ok] Built hybrid index in {self.index_dir}: "
            f"{len(df):,} chunks, dense shape={vecs.shape}, model={EMBED_MODEL_NAME}"
        )

    def load(self) -> None:
        if self._chunks is not None:
            return
        meta_path = self.index_dir / "chunks_meta.parquet"
        if not meta_path.exists():
            raise FileNotFoundError(
                f"Hybrid index not found in {self.index_dir}. Run: python -m aging_hoosiers.rag.retriever"
            )
        with (self.index_dir / "bm25.pkl").open("rb") as f:
            self._bm25 = pickle.load(f)
        self._embeddings = np.load(self.index_dir / "embeddings.npy")
        self._chunks = pd.read_parquet(meta_path).reset_index(drop=True)

    def search(
        self,
        query: str,
        top_k: int = 5,
        candidate_k: int = 30,
        rrf_k: int = 60,
        topic_filter: str | None = None,
    ) -> list[RetrievedChunk]:
        self.load()
        assert self._bm25 is not None and self._embeddings is not None and self._chunks is not None

        q_tokens = tokenize(query)
        # BM25 scores
        bm25_scores = self._bm25.get_scores(q_tokens) if q_tokens else np.zeros(len(self._chunks))
        bm25_order = np.argsort(-bm25_scores)[:candidate_k]
        bm25_rank_map = {int(idx): rank + 1 for rank, idx in enumerate(bm25_order) if bm25_scores[idx] > 0}

        # Dense cosine similarity
        q_vec = next(self._get_embedder().embed([query])).astype(np.float32)
        q_vec = q_vec / (np.linalg.norm(q_vec) + 1e-12)
        dense_scores = self._embeddings @ q_vec
        dense_order = np.argsort(-dense_scores)[:candidate_k]
        dense_rank_map = {int(idx): rank + 1 for rank, idx in enumerate(dense_order)}

        # Reciprocal Rank Fusion + lightweight lexical/title rerank boost
        candidates = set(bm25_rank_map.keys()) | set(dense_rank_map.keys())
        q_token_set = set(q_tokens)
        scored: list[tuple[float, int]] = []

        for idx in candidates:
            row = self._chunks.iloc[idx]
            if topic_filter and row["topic"] != topic_filter:
                continue
            b_rank = bm25_rank_map.get(idx)
            d_rank = dense_rank_map.get(idx)
            rrf = (1.0 / (rrf_k + b_rank) if b_rank else 0.0) + (1.0 / (rrf_k + d_rank) if d_rank else 0.0)

            # Lightweight second-stage reranking boost for exact query term overlap in title/section
            header_tokens = set(tokenize(f"{row['title']} {row['section']}"))
            overlap = len(q_token_set & header_tokens) / max(len(q_token_set), 1)
            final_score = rrf * (1.0 + 0.25 * overlap)
            scored.append((final_score, idx))

        scored.sort(key=lambda x: -x[0])

        # Enforce mild document diversity (max 2 chunks per doc_id in top_k)
        results: list[RetrievedChunk] = []
        doc_counts: dict[str, int] = {}
        for score, idx in scored:
            row = self._chunks.iloc[idx]
            doc_id = str(row["doc_id"])
            if doc_counts.get(doc_id, 0) >= 2 and len(scored) > top_k:
                continue
            doc_counts[doc_id] = doc_counts.get(doc_id, 0) + 1
            page_val = int(row["page"])
            results.append(
                RetrievedChunk(
                    chunk_id=str(row["chunk_id"]),
                    doc_id=doc_id,
                    title=str(row["title"]),
                    source_url=str(row["source_url"]),
                    section=str(row["section"]),
                    page=page_val if page_val > 0 else None,
                    topic=str(row["topic"]),
                    text=str(row["text"]),
                    score=float(score),
                    bm25_rank=bm25_rank_map.get(idx),
                    dense_rank=dense_rank_map.get(idx),
                )
            )
            if len(results) >= top_k:
                break

        return results


def main() -> None:
    retriever = HybridRetriever()
    retriever.build_index()


if __name__ == "__main__":
    main()
