# Who Will Care for Aging Hoosiers?

A reproducible Indiana county eldercare demand, workforce, and care-gap analytics pipeline — built with Python, Parquet, DuckDB SQL, and automated `pytest` quality checks. Inspired by the *Wall Street Journal*'s 10-part series *"The Economics of Growing Old"* (Nov–Dec 2026).

![Indiana County Eldercare Demand & Care-Gap Map](outputs/indiana_care_gap_map.png)

## Key Week 1 Findings

- **Indiana's 80+ Surge:** STATS Indiana (IBRC) projects Indiana's 80+ population grows **+72.5% from 2020 to 2040** (**254,426 → 439,008**, +184,582 residents) and **+62.8% from 2025 to 2040** (**269,641 → 439,008**), lifting the statewide 80+ share from **3.9% (2025)** to **6.2% (2040)**.
- **Indiana's "Beds Without Hands" Paradox:** Compared with the 12-state Midwest and U.S. benchmarks:
  - **Home-Care Workforce Deficit:** Indiana has **199.2** Home Health & Personal Care Aides per 1,000 residents 80+ (57,050 aides; median wage **$16.86/hr**), trailing both the **Midwest (248.0 per 1,000; $17.27/hr)** by **-20%** and the **U.S. (287.6 per 1,000; $16.71/hr)** by **-31%**.
  - **Nursing-Home Staffing Lag:** Indiana has *more* certified nursing-home beds per 1,000 residents 80+ (**169.4**) than the Midwest (**135.7**) or U.S. (**103.9**), yet lower actual direct-care aide staffing (**2.27 aide hours per resident-day** vs. **2.49 Midwest** and **2.42 U.S.**).
- **Top 5 Highest Care-Gap Indiana Counties (out of 92):**
  1. **Lake County** (Index **71.9**, High Risk) — +64.8% 80+ growth (20,989 → 34,593), 11.1% 65+ poverty, 68.7 NH beds/1k 80+ in 2040, 2.04 aide HPRD.
  2. **Spencer County** (Index **69.0**, High Risk) — 7.9% 80+ share in 2040, 10.9% 65+ poverty, 1 nursing home (40.7 beds/1k 80+ in 2040), 2.03 aide HPRD.
  3. **LaPorte County** (Index **69.0**, High Risk) — +61.8% 80+ growth (4,964 → 8,031), 28.4% 65+ living alone, 2.00 aide HPRD.
  4. **Harrison County** (Index **68.8**, High Risk) — +70.5% 80+ growth (1,799 → 3,067), 7.8% 80+ share, 7 home-health aide agencies, 2.10 aide HPRD.
  5. **Steuben County** (Index **66.7**, High Risk) — +79.5% 80+ growth (1,723 → 3,093), 9.1% 80+ share in 2040, 2 nursing homes (56.3 beds/1k 80+ in 2040).
- **Nursing-Home Deserts:** **Parke County** (#9, Index 64.9; 1,109 projected 80+ residents, 32.6% 65+ living alone) and **Benton County** (#64, Index 43.9; 508 projected 80+ residents) have **zero** CMS-certified nursing homes.
- **The WSJ Putnam County (Greencastle) Surprise:** Putnam County ranks **#88 of 92** (Index **32.2**, Lower Risk) thanks to relatively strong local bed supply (5 nursing homes, 134.7 beds/1k 80+ in 2040) and moderate +47.2% 80+ growth — underscoring that if even Greencastle feels the eldercare squeeze, far sharper strain is coming for Indiana's top-decile counties.

## County Care-Gap Index Methodology

Each of Indiana's 92 counties is scored on a transparent **0–100 composite percentile-rank index** (`sql/mart/03_marts.sql`) across four weighted pillars:

| Pillar | Weight | Underlying Indicators |
| :--- | :---: | :--- |
| **Demographic Demand Pressure** | **35%** | Projected 80+ growth 2025→2040 (20%) + Projected 2040 80+ population share (15%) |
| **Social & Economic Vulnerability** | **20%** | Share of 65+ living alone, ACS B09020 (10%) + 65+ poverty rate, ACS B17001 (10%) |
| **Care Supply Deficit** | **35%** | Inverse Home-Health aide agencies per 1k 80+ in 2040 (10%) + Inverse NH beds per 1k 80+ in 2040 (15%) + Inverse PBJ aide HPRD (10%, missing/0-NH counties scored at 1.0) |
| **Affordability & Workforce Strain** | **10%** | Inverse median household income, ACS B19013 (10%) |

## Repository Structure

```text
aging-hoosiers/
├── Makefile                        # make setup | download | build | map | test | all
├── pyproject.toml                  # Python project config & dependencies
├── src/aging_hoosiers/
│   ├── config.py                   # Paths, FIPS maps, Midwest region constants
│   ├── download.py                 # Reproducible raw data fetcher (CMS API, Census, BLS, Cooper)
│   ├── ingest_stats_indiana.py     # POST scraper/parser for STATS Indiana 92-county projections
│   ├── ingest_census.py            # Census Vintage 2025 baseline + ACS 2024 5-year tables
│   ├── ingest_cms.py               # CMS Home Health + ZCTA-to-county crosswalk + NH + PBJ staffing
│   ├── ingest_workforce.py         # BLS OEWS May 2025 (31-1120) + Weldon Cooper state projections
│   ├── build_mart.py               # Runs staging -> intermediate -> mart SQL into DuckDB
│   └── viz_map.py                  # Static PNG & interactive Plotly HTML county maps
├── sql/
│   ├── staging/01_staging.sql
│   ├── intermediate/02_intermediate.sql
│   └── mart/03_marts.sql
├── tests/test_mart.py              # Automated pytest data quality suite (8 checks)
├── data/sample/                    # Tracked small CSV extracts for quick inspection
└── outputs/                        # Static PNG & interactive HTML maps
```

## Quickstart

```bash
make setup     # Create .venv and install package + dev dependencies
make download  # Download raw public datasets into data/raw/
make build     # Run all ingestion scripts -> Parquet -> DuckDB mart
make map       # Generate outputs/indiana_care_gap_map.png & .html
make test      # Run pytest data quality suite against data/mart/care_gap.duckdb
```

## Data Sources

- **STATS Indiana (Indiana Business Research Center):** County Population Projections by 5-Year Age Groups (2020–2050)
- **U.S. Census Bureau:** Vintage 2025 County Age-Sex Estimates; ACS 2024 5-Year Tables (B09020, B17001, B19013); 2020 ZCTA-to-County Crosswalk; 2024 Cartographic Boundary Files (5m)
- **CMS Provider Data Catalog:** Care Compare Home Health Agencies & ZIP Service Areas (Oct 2026), Nursing Home Provider Info (Nov 2026), Payroll-Based Journal Daily Nurse Staffing (CY 2026 Q2)
- **Bureau of Labor Statistics:** OEWS May 2025 (Occupation 31-1120: Home Health and Personal Care Aides — State & Indiana Metro/Nonmetro)
- **University of Virginia Weldon Cooper Center:** National Population Projections V2026 (State-Level Midwest & U.S. Benchmarks)

## Week 2: Production-Style GenAI / RAG + Validated Text-to-SQL Layer

The `src/aging_hoosiers/rag/` package adds a CPU-friendly, citation-grounded Q&A layer over both the DuckDB Care-Gap mart and 19 official Medicare & Indiana eldercare policy documents:

- **Policy Corpus (`rag/ingest_corpus.py`):** Snapshots 19 official HTML & PDF documents (Medicare.gov LTC/Home Health/SNF/Hospice + CMS Pub. 10969 booklet; Indiana PathWays overview/eligibility/FAQ/members/docs + CMS-approved July 2025 1915(c) Waiver PDF; Indiana A&D Waiver, HCBS Waiting List, DSW Workforce Plan PDF, Bureau of Better Aging, AAA Service Area Map PDF; CICOA Waivers, ADRC & 2024 Solutions Guide PDF) with SHA-256 hashes in `data/snapshots/manifest.json`, parsed into **1,039 section- and page-aware overlapping chunks** (`data/processed/rag_chunks.parquet`).
- **CPU-Friendly Hybrid Retrieval (`rag/retriever.py`):** Combines **BM25** (`rank_bm25`) + **ONNX dense embeddings** (`fastembed` `BAAI/bge-small-en-v1.5`, 384-dim) fused via **Reciprocal Rank Fusion (RRF)** with a lightweight title/section lexical reranking boost and per-document diversity cap.
- **Read-Only, AST-Validated Text-to-SQL (`rag/text_to_sql.py`):** Parses generated SQL with `sqlglot` (DuckDB dialect), allowing only single `SELECT` / `WITH ... SELECT` statements against the 4 allowlisted mart tables, blocking all DDL/DML/file-read/extension commands (`DROP`, `DELETE`, `INSERT`, `UPDATE`, `COPY`, `ATTACH`, `PRAGMA`, `LOAD`, `read_csv`, `read_parquet`, `httpfs`, etc.), capping `LIMIT <= 100`, and executing in `read_only=True` mode. Supports OpenAI-compatible / xAI Grok APIs (`XAI_API_KEY` or `OPENAI_API_KEY`) with a deterministic offline fallback.
- **Router, Guardrails, Citations & Tracing (`rag/router.py`, `pipeline.py`, `tracing.py`, `cli.py`):** Routes every query into `numeric`, `policy`, `hybrid`, or `out_of_scope` (refusing personal medical, legal/estate, or unrelated asks), attaches strict inline citations (`[1]`, `[2]`, ...), and logs structured JSONL traces to `outputs/traces.jsonl`.

### CLI Examples

```bash
# Build policy corpus + hybrid BM25/ONNX index
.venv/bin/python -m aging_hoosiers.rag.ingest_corpus
.venv/bin/python -m aging_hoosiers.rag.retriever

# Ask a Medicare/Indiana policy question
.venv/bin/python -m aging_hoosiers.rag.cli "Does Medicare pay for long-term custodial nursing home care?"

# Ask a hybrid Indiana county + PathWays question
.venv/bin/python -m aging_hoosiers.rag.cli "In Lake County, what is the projected 80+ growth and who is eligible for Indiana PathWays for Aging?"

# Run the combined Week 1 + Week 2 pytest suite (45 tests)
.venv/bin/pytest -v
```

## Interactive Streamlit App (`app/streamlit_app.py`)

![Streamlit App Preview](outputs/streamlit_app_preview.png)

Launch the interactive 3-tab Indiana Care-Gap Map & Grounded GenAI Assistant locally:

```bash
make app
# or directly:
.venv/bin/streamlit run app/streamlit_app.py
```

- **Tab 1 — Indiana Care-Gap Map & County Inspector:** Interactive 92-county Plotly choropleth across 7 eldercare metrics, quick-select county presets (Lake #1, Putnam / WSJ feature, Parke 0 NH, Hamilton fastest growth, Brown oldest by 2040), 2020–2050 80+ projection curve, Indiana vs. Midwest/U.S. supply benchmarks, and a searchable 92-county table.
- **Tab 2 — "Ask the Map" GenAI Assistant:** Chat UI backed by `AgingHoosiersPipeline` with 4 starter prompts (`hybrid`, `numeric`, `policy`, `out_of_scope`), route/latency/provider badges, expandable **Sources & Citations** (clickable URLs, sections, PDF pages), and expandable **Validated SQL & Query Results**.
- **Tab 3 — Observability & Traces:** Live metrics, route distribution chart, and recent-traces table read from `outputs/traces.jsonl`.
