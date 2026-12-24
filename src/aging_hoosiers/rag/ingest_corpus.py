"""Snapshot official Medicare & Indiana eldercare policy sources and chunk into Parquet."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests
from bs4 import BeautifulSoup
from pypdf import PdfReader

from aging_hoosiers.config import (
    DATA_PROCESSED,
    DATA_SNAPSHOTS,
    RAG_CHUNKS_PATH,
    USER_AGENT,
)

VERIFY_CACHE_DIR = Path("/workspace/aging-portfolio/verify")


@dataclass(frozen=True)
class CorpusSource:
    doc_id: str
    title: str
    source_url: str
    topic: str
    fmt: str  # "html" or "pdf"
    verify_filename: str | None = None


CORPUS_SOURCES: list[CorpusSource] = [
    # Medicare.gov official coverage pages & booklet
    CorpusSource(
        doc_id="medicare_ltc",
        title="Medicare.gov: Long-Term Care Coverage",
        source_url="https://www.medicare.gov/coverage/long-term-care",
        topic="medicare_coverage",
        fmt="html",
        verify_filename="mcr_ltc.html",
    ),
    CorpusSource(
        doc_id="medicare_home_health",
        title="Medicare.gov: Home Health Services Coverage",
        source_url="https://www.medicare.gov/coverage/home-health-services",
        topic="medicare_coverage",
        fmt="html",
        verify_filename="mcr_hh.html",
    ),
    CorpusSource(
        doc_id="medicare_snf",
        title="Medicare.gov: Skilled Nursing Facility (SNF) Care",
        source_url="https://www.medicare.gov/coverage/skilled-nursing-facility-care",
        topic="medicare_coverage",
        fmt="html",
        verify_filename="mcr_snf.html",
    ),
    CorpusSource(
        doc_id="medicare_hospice",
        title="Medicare.gov: Hospice Care Coverage",
        source_url="https://www.medicare.gov/coverage/hospice-care",
        topic="medicare_coverage",
        fmt="html",
        verify_filename="mcr_hospice.html",
    ),
    CorpusSource(
        doc_id="medicare_home_health_booklet",
        title="CMS / Medicare Publication 10969: Medicare and Home Health Care",
        source_url="https://www.medicare.gov/publications/10969-medicare-and-home-health-care.pdf",
        topic="medicare_coverage",
        fmt="pdf",
        verify_filename="mcr_hh_pub.pdf",
    ),
    # Indiana PathWays for Aging & Medicaid HCBS
    CorpusSource(
        doc_id="in_pathways_home",
        title="Indiana PathWays for Aging: Program Overview",
        source_url="https://www.in.gov/pathways/",
        topic="indiana_pathways",
        fmt="html",
        verify_filename="pathways.html",
    ),
    CorpusSource(
        doc_id="in_pathways_eligibility",
        title="Indiana PathWays for Aging: Who Is Eligible",
        source_url="https://www.in.gov/pathways/who-is-eligible-for-the-pathways-program",
        topic="indiana_pathways",
        fmt="html",
        verify_filename="pw_elig.html",
    ),
    CorpusSource(
        doc_id="in_pathways_faq",
        title="Indiana PathWays for Aging: Frequently Asked Questions",
        source_url="https://www.in.gov/pathways/frequently-asked-questions",
        topic="indiana_pathways",
        fmt="html",
        verify_filename="pw_faq.html",
    ),
    CorpusSource(
        doc_id="in_pathways_members",
        title="Indiana PathWays for Aging: Members and Caregivers",
        source_url="https://www.in.gov/pathways/members-and-caregivers",
        topic="indiana_pathways",
        fmt="html",
        verify_filename="pw_members.html",
    ),
    CorpusSource(
        doc_id="in_pathways_docs",
        title="Indiana PathWays for Aging: Important Information and Documents",
        source_url="https://www.in.gov/pathways/important-information-and-documents",
        topic="indiana_pathways",
        fmt="html",
        verify_filename="pw_docs.html",
    ),
    CorpusSource(
        doc_id="in_pathways_waiver_pdf",
        title="Indiana FSSA: CMS-Approved PathWays for Aging 1915(c) Waiver (July 2025)",
        source_url="https://www.in.gov/dA/6c87ed28cd/PW-July2025.PDF?language_id=1",
        topic="indiana_pathways",
        fmt="pdf",
        verify_filename=None,
    ),
    CorpusSource(
        doc_id="in_ad_waiver",
        title="Indiana Medicaid: Aged and Disabled (A&D) Waiver",
        source_url="https://www.in.gov/medicaid/members/home-and-community-based-services/aged-and-disabled-waiver/",
        topic="indiana_medicaid_waivers",
        fmt="html",
        verify_filename="ad_waiver.html",
    ),
    CorpusSource(
        doc_id="in_hcbs_waitlist",
        title="Indiana FSSA DDARS: HCBS Waiver Waiting List Information",
        source_url="https://www.in.gov/fssa/ddars/resources/individuals/hcbs-waiver-waiting-list-information",
        topic="indiana_medicaid_waivers",
        fmt="html",
        verify_filename="waitlist.html",
    ),
    CorpusSource(
        doc_id="in_dsw_plan_pdf",
        title="Indiana FSSA: Direct Service Workforce (DSW) Plan & Report",
        source_url="https://www.in.gov/dA/0d77711a97/2022DSWReport_FINAL.pdf?language_id=1",
        topic="indiana_workforce",
        fmt="pdf",
        verify_filename=None,
    ),
    CorpusSource(
        doc_id="in_bureau_better_aging",
        title="Indiana FSSA: Bureau of Better Aging (BBA)",
        source_url="https://www.in.gov/fssa/ddars/bba/",
        topic="indiana_aaa_resources",
        fmt="html",
        verify_filename="da.html",
    ),
    CorpusSource(
        doc_id="in_aaa_map_pdf",
        title="Indiana FSSA: Area Agencies on Aging (AAA) Service Area Map & Directory",
        source_url="https://www.in.gov/fssa/ddars/files/AAA_Map.pdf",
        topic="indiana_aaa_resources",
        fmt="pdf",
        verify_filename="aaa_map.pdf",
    ),
    # CICOA Aging & In-Home Solutions (Central Indiana AAA)
    CorpusSource(
        doc_id="cicoa_waivers",
        title="CICOA: Indiana Medicaid Waivers & PathWays Guide",
        source_url="https://cicoa.org/resource-center/medicaid-waivers/",
        topic="indiana_aaa_resources",
        fmt="html",
        verify_filename="cicoa_waivers.html",
    ),
    CorpusSource(
        doc_id="cicoa_adrc",
        title="CICOA: Aging and Disability Resource Center (ADRC) Overview",
        source_url="https://cicoa.org/resource-center/aging-disability-resource-center-overview/",
        topic="indiana_aaa_resources",
        fmt="html",
        verify_filename="cicoa_adrc.html",
    ),
    CorpusSource(
        doc_id="cicoa_solutions_guide_pdf",
        title="CICOA: 2024 Solutions Guide for Older Adults & Caregivers",
        source_url="https://cicoa.org/wp-content/uploads/2024/01/2024-Solutions-Guide-Final.pdf",
        topic="indiana_aaa_resources",
        fmt="pdf",
        verify_filename=None,
    ),
]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def snapshot_sources(force_download: bool = False) -> list[dict]:
    """Copy verified snapshots or download fresh copies into data/snapshots/ and write manifest.json."""
    DATA_SNAPSHOTS.mkdir(parents=True, exist_ok=True)
    manifest: list[dict] = []
    headers = {"User-Agent": USER_AGENT}
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    for src in CORPUS_SOURCES:
        out_path = DATA_SNAPSHOTS / f"{src.doc_id}.{src.fmt}"
        status = "existing"

        if not out_path.exists() or force_download:
            cached = VERIFY_CACHE_DIR / src.verify_filename if src.verify_filename else None
            if cached and cached.exists() and not force_download:
                shutil.copy2(cached, out_path)
                status = "copied_verified"
            else:
                try:
                    resp = requests.get(src.source_url, headers=headers, timeout=45)
                    resp.raise_for_status()
                    out_path.write_bytes(resp.content)
                    status = "downloaded"
                except Exception as exc:
                    print(f"[warn] Failed to fetch {src.doc_id} ({src.source_url}): {exc}")
                    continue

        if out_path.stat().st_size < 500:
            print(f"[warn] Skipping tiny/empty snapshot {out_path.name} ({out_path.stat().st_size} bytes)")
            continue

        entry = {
            "doc_id": src.doc_id,
            "title": src.title,
            "source_url": src.source_url,
            "topic": src.topic,
            "format": src.fmt,
            "filename": out_path.name,
            "bytes": out_path.stat().st_size,
            "sha256": _sha256_file(out_path),
            "retrieved_at": now_iso,
        }
        manifest.append(entry)
        print(f"  [{status}] {src.doc_id}.{src.fmt} ({entry['bytes']:,} bytes)")

    manifest_path = DATA_SNAPSHOTS / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"[ok] Wrote {len(manifest)} documents to {manifest_path}")
    return manifest


def _clean_text(text: str) -> str:
    text = text.replace("\u00a0", " ").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _split_overlapping(text: str, target_chars: int = 900, overlap_chars: int = 160) -> list[str]:
    """Split text into sentence-aware overlapping chunks."""
    text = _clean_text(text)
    if not text:
        return []
    if len(text) <= target_chars:
        return [text]

    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\(\[])|\n\n+", text)
    chunks: list[str] = []
    cur: list[str] = []
    cur_len = 0

    for sent in sentences:
        sent = sent.strip()
        if not sent:
            continue
        if len(sent) > target_chars * 1.4:
            # Hard-wrap very long unbroken blocks (e.g., PDF tables)
            for i in range(0, len(sent), target_chars - overlap_chars):
                piece = sent[i : i + target_chars].strip()
                if len(piece) >= 80:
                    chunks.append(piece)
            continue

        if cur_len + len(sent) + 1 > target_chars and cur:
            chunk_str = " ".join(cur).strip()
            if len(chunk_str) >= 80:
                chunks.append(chunk_str)
            # Keep tail overlap sentences
            tail: list[str] = []
            tail_len = 0
            for prev in reversed(cur):
                if tail_len + len(prev) + 1 <= overlap_chars:
                    tail.insert(0, prev)
                    tail_len += len(prev) + 1
                else:
                    break
            cur = tail + [sent]
            cur_len = sum(len(x) + 1 for x in cur)
        else:
            cur.append(sent)
            cur_len += len(sent) + 1

    if cur:
        chunk_str = " ".join(cur).strip()
        if len(chunk_str) >= 60:
            chunks.append(chunk_str)

    return chunks


def parse_html_sections(html_path: Path) -> list[tuple[str, int | None, str]]:
    """Return list of (section_heading, page=None, section_text) from an HTML snapshot."""
    soup = BeautifulSoup(html_path.read_text(encoding="utf-8", errors="ignore"), "lxml")
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "svg", "form", "iframe"]):
        tag.decompose()
    # Remove common boilerplate blocks
    for cls_kw in ("breadcrumb", "cookie", "skip-link", "sidebar", "social-share", "menu"):
        for el in soup.select(f"[class*='{cls_kw}'], [id*='{cls_kw}']"):
            el.decompose()

    root = soup.find("main") or soup.find("article") or soup.body or soup
    sections: list[tuple[str, int | None, str]] = []
    current_heading = "Overview"
    buf: list[str] = []

    for el in root.find_all(["h1", "h2", "h3", "h4", "p", "li", "dt", "dd", "tr"]):
        if el.name in ("h1", "h2", "h3", "h4"):
            heading_txt = _clean_text(el.get_text(" ", strip=True))
            if heading_txt and len(heading_txt) <= 180:
                if buf:
                    sections.append((current_heading, None, "\n".join(buf)))
                    buf = []
                current_heading = heading_txt
        else:
            txt = _clean_text(el.get_text(" ", strip=True))
            if txt and len(txt) >= 20:
                # Avoid duplicating nested p inside li
                if el.name == "p" and el.find_parent("li") is not None:
                    continue
                buf.append(txt)

    if buf:
        sections.append((current_heading, None, "\n".join(buf)))

    return sections


def parse_pdf_pages(pdf_path: Path, max_pages: int = 120) -> list[tuple[str, int | None, str]]:
    """Extract text page-by-page from a PDF, preserving exact 1-based page numbers."""
    reader = PdfReader(str(pdf_path))
    sections: list[tuple[str, int | None, str]] = []
    total_pages = min(len(reader.pages), max_pages)

    for page_idx in range(total_pages):
        try:
            raw = reader.pages[page_idx].extract_text() or ""
        except Exception:
            continue
        cleaned = _clean_text(raw)
        if len(cleaned) < 60:
            continue
        # Use first short non-numeric line as section hint
        first_line = next(
            (ln.strip() for ln in cleaned.splitlines() if 5 <= len(ln.strip()) <= 110 and not ln.strip().isdigit()),
            f"Page {page_idx + 1}",
        )
        sections.append((first_line, page_idx + 1, cleaned))

    return sections


def build_chunks(manifest: list[dict]) -> pd.DataFrame:
    rows: list[dict] = []
    for entry in manifest:
        path = DATA_SNAPSHOTS / entry["filename"]
        if entry["format"] == "html":
            sections = parse_html_sections(path)
        else:
            sections = parse_pdf_pages(path)

        chunk_num = 0
        for section, page, text in sections:
            for piece in _split_overlapping(text):
                chunk_num += 1
                rows.append(
                    {
                        "chunk_id": f"{entry['doc_id']}__c{chunk_num:04d}",
                        "doc_id": entry["doc_id"],
                        "title": entry["title"],
                        "source_url": entry["source_url"],
                        "section": section[:160],
                        "page": int(page) if page is not None else -1,
                        "topic": entry["topic"],
                        "retrieved_at": entry["retrieved_at"],
                        "text": piece,
                    }
                )

    df = pd.DataFrame(rows)
    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    df.to_parquet(RAG_CHUNKS_PATH, index=False)
    print(f"[ok] Saved {len(df):,} chunks across {df['doc_id'].nunique()} docs -> {RAG_CHUNKS_PATH}")
    return df


def main() -> None:
    manifest = snapshot_sources()
    build_chunks(manifest)


if __name__ == "__main__":
    main()
