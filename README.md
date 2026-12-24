# Who Will Care for Aging Hoosiers?

[![CI](https://github.com/TodorPapazov/aging-hoosiers/actions/workflows/ci.yml/badge.svg)](https://github.com/TodorPapazov/aging-hoosiers/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![DuckDB](https://img.shields.io/badge/DuckDB-Analytics%20Mart-FFF000?logo=duckdb&logoColor=black)
![Streamlit](https://img.shields.io/badge/Streamlit-Interactive%20Map%20%26%20Chat-FF4B4B?logo=streamlit&logoColor=white)

An end-to-end **Indiana county eldercare supply-vs.-demand analytics pipeline, interactive map, and production-style GenAI / RAG + Text-to-SQL assistant** — inspired by the *Wall Street Journal*'s 10-part series *"The Economics of Growing Old"* (Nov–Dec 2026), which spotlighted Greencastle (Putnam County), Indiana.

![Indiana County Eldercare Demand & Care-Gap Map](docs/assets/indiana_care_gap_map.png)

---

## Executive Story & Key Findings

1. **Indiana's 80+ Wave (+72.5%):** STATS Indiana (Indiana Business Research Center) projects Indiana's 80+ population surges from **254,426 (2020)** → **269,641 (2025)** → **439,008 (2040)** — **+72.5% from 2020 to 2040** (+184,582 residents) and **+62.8% from 2025 to 2040**, lifting the statewide 80+ share from **3.9% to 6.2%**.
2. **The "Beds Without Hands" Paradox:** Indiana actually has *more* CMS-certified nursing-home beds per 1,000 residents 80+ (**169.4**) than the 12-state Midwest (**135.7**) or U.S. (**103.9**) — **yet** trails both on direct-care workforce:
   - **Home-Care Aide Deficit:** Only **199.2** Home Health & Personal Care Aides per 1,000 residents 80+ (57,050 aides; **$16.86/hr** median), trailing the **Midwest (248.0; $17.27/hr)** by **-20%** and the **U.S. (287.6; $16.71/hr)** by **-31%**.
   - **Nursing-Home Staffing Lag:** Actual CMS Payroll-Based Journal (PBJ) direct-care aide staffing averages **2.27 hours per resident-day (HPRD)** vs. **2.49 Midwest** and **2.42 U.S.**
3. **The Greencastle / Putnam County Surprise (WSJ Hook):** Putnam County ranks **#88 of 92** (Index **32.2**, Lower Risk) thanks to relatively strong local bed supply (5 nursing homes, 134.7 beds/1k 80+ in 2040) and moderate +47.2% 80+ growth. *If even Greencastle is visibly feeling the eldercare squeeze, far sharper strain is coming for Indiana's top-decile counties.*
4. **Two Nursing-Home Deserts:** **Parke County** (#9 overall, Index **64.9**; 1,109 projected 80+ residents, 32.6% 65+ living alone, 11.9% 65+ poverty) and **Benton County** (#64, Index **43.9**) have **zero** CMS-certified nursing homes.

### Top 5 Highest Care-Gap Indiana Counties (out of 92)

| Rank | County | Care-Gap Index | 80+ Pop (2025 → 2040) | 80+ Growth | 2040 80+ Share | NH Beds / 1k 80+ (2040) | PBJ Aide HPRD |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **#1** | **Lake County** | **71.9** (High Risk) | 20,989 → 34,593 | +64.8% | 6.9% | 68.7 | 2.04 |
| **#2** | **Spencer County** | **69.0** (High Risk) | 960 → 1,474 | +53.5% | 7.9% | 40.7 | 2.03 |
| **#3** | **LaPorte County** | **69.0** (High Risk) | 4,964 → 8,031 | +61.8% | 7.4% | 93.5 | 2.00 |
| **#4** | **Harrison County** | **68.8** (High Risk) | 1,799 → 3,067 | +70.5% | 7.8% | 92.9 | 2.10 |
| **#5** | **Steuben County** | **66.7** (High Risk) | 1,723 → 3,093 | +79.5% | 9.1% | 56.3 | 2.13 |

*(Fastest 80+ growth: **Hamilton County** at **+105.7%**; oldest by 2040: **Brown County** at **10.0%** 80+ share with **1.67 aide HPRD**.)*

---

## System Architecture

```mermaid
flowchart LR
    subgraph Sources["Public Data & Policy Sources"]
        D1["STATS Indiana (IBRC)<br/>92-County Projections"]
        D2["Census Vintage 2025<br/>& ACS 2024 5-Yr"]
        D3["CMS Care Compare<br/>HH + NH + PBJ Staffing"]
        D4["BLS OEWS May 2025<br/>& Weldon Cooper V2026"]
        P1["19 Official Policy Docs<br/>Medicare.gov, FSSA PathWays,<br/>Waiver PDFs, CICOA"]
    end

    subgraph Storage["Processed Layer"]
        PQ["Parquet Tables<br/>(data/processed/)"]
        DB["DuckDB Care-Gap Mart<br/>(4 Mart Tables, 92 Counties)"]
        IDX["Hybrid Index (CPU)<br/>BM25 + fastembed ONNX BGE-small"]
    end

    subgraph GenAI["Grounded GenAI Assistant (src/aging_hoosiers/rag/)"]
        RT["Query Router<br/>numeric | policy | hybrid | out_of_scope"]
        SQL["AST-Validated Text-to-SQL<br/>(sqlglot + read_only DuckDB)"]
        RET["Hybrid Retriever<br/>(BM25 + Dense RRF + Rerank)"]
        SYN["Citation-Grounded Synthesizer<br/>+ JSONL Observability Traces"]
    end

    subgraph UI["Interactive Experience"]
        ST["Streamlit 3-Tab App<br/>Map + Ask the Map Chat + Traces"]
        EV["Golden Eval Harness (44 cases)<br/>& GitHub Actions CI"]
    end

    D1 & D2 & D3 & D4 --> PQ --> DB
    P1 --> IDX
    ST --> RT
    RT -->|numeric / hybrid| SQL --> DB
    RT -->|policy / hybrid| RET --> IDX
    SQL & RET --> SYN --> ST
    EV --> RT
```

---

## Interactive Streamlit App (`app/streamlit_app.py`)

![Streamlit App Preview](docs/assets/streamlit_app_preview.png)

- **Tab 1 — Indiana Care-Gap Map & County Inspector:** 92-county interactive Plotly choropleth across 7 eldercare metrics, quick-select county presets (Lake #1, Putnam / WSJ, Parke 0 NH, Hamilton fastest growth, Brown oldest), 2020–2050 80+ projection curve, Indiana vs. Midwest/U.S. supply benchmarks, and a searchable 92-county table.
- **Tab 2 — "Ask the Map" GenAI Assistant:** Chat UI wired to `AgingHoosiersPipeline` with 4 starter prompts (`hybrid`, `numeric`, `policy`, `out_of_scope`), route/latency/provider badges, expandable **Sources & Citations** (clickable official URLs, sections, PDF page numbers), and expandable **Validated SQL & Query Results**.
- **Tab 3 — Observability & Traces:** Live KPIs, route distribution chart, and recent-traces table read from `outputs/traces.jsonl`.

---

## Evaluation Scorecard (`docs/EVAL_REPORT.md`)

Evaluated automatically across **44 curated golden QA cases** (`evals/golden_qa.jsonl`) spanning `numeric` (13), `policy` (12), `hybrid` (11), and `out_of_scope` / adversarial SQL-injection & medical/legal refusal cases (8):

| Metric | Result | Quality Gate |
| :--- | :---: | :---: |
| **Route Classification Accuracy** | **100.0%** (44 / 44) | ≥ 90.0% |
| **Policy Retrieval Recall@5** | **100.0%** (23 / 23) | ≥ 85.0% |
| **Read-Only SQL Execution Accuracy** | **100.0%** (24 / 24) | 100.0% |
| **Numeric Ground-Truth Match Rate** | **100.0%** (24 / 24) | ≥ 90.0% |
| **Inline Citation Grounding Rate** | **100.0%** (36 / 36) | 100.0% |
| **Guardrail Refusal Precision / Recall** | **100.0% / 100.0%** | ≥ 95% / 100% |
| **Adversarial SQL Leaks** | **0** | 0 |
| **End-to-End Latency (p50 / p95, CPU)** | **54.3 ms / 86.0 ms** | < 500 ms |

Full scorecard: [`docs/EVAL_REPORT.md`](docs/EVAL_REPORT.md).

---

## County Care-Gap Index Methodology

Each of Indiana's 92 counties is scored on a transparent **0–100 composite percentile-rank index** (`sql/mart/03_marts.sql`) across four weighted pillars:

| Pillar | Weight | Underlying Indicators |
| :--- | :---: | :--- |
| **Demographic Demand Pressure** | **35%** | Projected 80+ growth 2025→2040 (20%) + Projected 2040 80+ population share (15%) |
| **Social & Economic Vulnerability** | **20%** | Share of 65+ living alone, ACS B09020 (10%) + 65+ poverty rate, ACS B17001 (10%) |
| **Care Supply Deficit** | **35%** | Inverse Home-Health aide agencies per 1k 80+ in 2040 (10%) + Inverse NH beds per 1k 80+ in 2040 (15%) + Inverse PBJ aide HPRD (10%; 0-NH counties scored at 1.0) |
| **Affordability & Workforce Strain** | **10%** | Inverse median household income, ACS B19013 (10%) |

---

## Quickstart

```bash
# 1. Setup virtual environment & install package
make setup

# 2. Download public datasets & build Parquet + DuckDB Care-Gap mart
make download && make build

# 3. Generate static PNG & interactive HTML county maps
make map

# 4. Snapshot 19 policy documents & build CPU hybrid BM25 + ONNX index
make rag-build

# 5. Launch the interactive Streamlit app
make app

# 6. Run golden evaluation scorecard & full pytest suite
make eval && make test
```

### CLI Usage

```bash
.venv/bin/python -m aging_hoosiers.rag.cli "In Lake County, what is the projected 80+ growth and who is eligible for Indiana PathWays for Aging?"
```

Optional live LLM mode: set `XAI_API_KEY` (xAI Grok) or `OPENAI_API_KEY` in your environment; without a key, the entire pipeline, CLI, Streamlit app, eval harness, and test suite run deterministically offline on CPU.

---

## Limitations & Responsible Use

- **County-level supply proxies:** CMS Home Health ZIP service areas are mapped to counties via the Census 2020 ZCTA-to-county crosswalk; agency presence indicates service coverage rather than guaranteed open client capacity.
- **Informational scope only:** Policy answers synthesize official Medicare.gov, Indiana FSSA PathWays, and CICOA snapshots and include inline citations to authoritative URLs. The assistant explicitly refuses personal medical, clinical, legal, or estate-planning advice.
