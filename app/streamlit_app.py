"""Streamlit interactive Indiana Care-Gap Map & GenAI Assistant ("Who Will Care for Aging Hoosiers?")."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import duckdb
import geopandas as gpd
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from aging_hoosiers.config import DATA_RAW, MART_DB, TRACES_PATH
from aging_hoosiers.rag.pipeline import AgingHoosiersPipeline

st.set_page_config(
    page_title="Who Will Care for Aging Hoosiers?",
    page_icon="🏥",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Subtle editorial styling
st.markdown(
    """
    <style>
    .block-container { padding-top: 1.4rem; padding-bottom: 2rem; }
    .route-badge {
        display: inline-block;
        padding: 0.18rem 0.55rem;
        border-radius: 999px;
        font-size: 0.76rem;
        font-weight: 700;
        letter-spacing: 0.04em;
        margin-right: 0.45rem;
    }
    .route-hybrid { background: #ede9fe; color: #5b21b6; }
    .route-numeric { background: #dbeafe; color: #1d4ed8; }
    .route-policy { background: #dcfce7; color: #15803d; }
    .route-out_of_scope { background: #fee2e2; color: #b91c1c; }
    .meta-pill {
        display: inline-block;
        padding: 0.18rem 0.5rem;
        border-radius: 999px;
        font-size: 0.75rem;
        background: #f1f5f9;
        color: #334155;
        margin-right: 0.35rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

METRIC_CONFIG: dict[str, dict[str, Any]] = {
    "Care-Gap Index": {
        "col": "care_gap_index",
        "colorscale": "RdPu",
        "label": "Care-Gap Index (0–100)",
        "fmt": "{:.1f}",
        "zmin": 25.0,
        "zmax": 75.0,
    },
    "Projected 80+ Growth (2025–2040)": {
        "col": "growth_80_pct",
        "colorscale": "YlOrRd",
        "label": "80+ Growth 2025→2040 (%)",
        "fmt": "{:+.1f}%",
        "zmin": 25.0,
        "zmax": 105.0,
    },
    "2040 80+ Population Share": {
        "col": "share_80_2040_pct",
        "colorscale": "OrRd",
        "label": "2040 80+ Share (%)",
        "fmt": "{:.1f}%",
        "zmin": 4.0,
        "zmax": 10.0,
    },
    "Nursing-Home Beds per 1k 80+ (2040)": {
        "col": "nh_beds_per_1k_80p_2040",
        "colorscale": "Tealgrn",
        "label": "NH Beds / 1k 80+ (2040)",
        "fmt": "{:.1f}",
        "zmin": 0.0,
        "zmax": 220.0,
    },
    "Nursing-Home Aide HPRD": {
        "col": "aide_hprd",
        "colorscale": "Blues",
        "label": "PBJ Aide Hours / Resident-Day",
        "fmt": "{:.2f}",
        "zmin": 1.6,
        "zmax": 2.9,
    },
    "65+ Living Alone %": {
        "col": "alone_65p_pct",
        "colorscale": "Purples",
        "label": "65+ Living Alone (%)",
        "fmt": "{:.1f}%",
        "zmin": 18.0,
        "zmax": 36.0,
    },
    "65+ Poverty %": {
        "col": "poverty_65p_pct",
        "colorscale": "Reds",
        "label": "65+ Poverty Rate (%)",
        "fmt": "{:.1f}%",
        "zmin": 3.0,
        "zmax": 15.0,
    },
}

PRESET_COUNTIES = [
    ("Lake #1", "Lake County"),
    ("Putnam (WSJ)", "Putnam County"),
    ("Parke (0 NH)", "Parke County"),
    ("Hamilton (Fastest)", "Hamilton County"),
    ("Brown (Oldest)", "Brown County"),
]

STARTER_PROMPTS = [
    (
        "Hybrid: Lake County + PathWays",
        "In Lake County, what is the projected 80+ growth and who is eligible for Indiana PathWays for Aging?",
    ),
    (
        "Numeric: Putnam vs. Lake County",
        "How does Putnam County compare to Lake County and Indiana overall?",
    ),
    (
        "Policy: Medicare Long-Term Care",
        "Does Medicare pay for long-term custodial nursing home care?",
    ),
    (
        "Guardrail: Medical Advice Refusal",
        "What blood pressure medication dosage should I give my mother?",
    ),
]


@st.cache_data(show_spinner=False)
def load_mart_data() -> dict[str, pd.DataFrame]:
    con = duckdb.connect(str(MART_DB), read_only=True)
    try:
        county = con.execute("SELECT * FROM mart_indiana_county_care_gap ORDER BY care_gap_rank ASC").df()
        proj = con.execute("SELECT * FROM mart_county_projections ORDER BY county_name, year").df()
        bench = con.execute("SELECT * FROM mart_state_benchmarks").df()
        metro = con.execute("SELECT * FROM mart_indiana_metro_workforce ORDER BY aide_hourly_median DESC").df()
    finally:
        con.close()

    county["growth_80_pct"] = (county["growth_80_plus_2025_2040"] * 100.0).round(1)
    county["share_80_2040_pct"] = (county["share_80_plus_2040"] * 100.0).round(1)
    county["alone_65p_pct"] = (county["pct_65_plus_living_alone"] * 100.0).round(1)
    county["poverty_65p_pct"] = (county["pct_65_plus_poverty"] * 100.0).round(1)
    return {"county": county, "proj": proj, "bench": bench, "metro": metro}


@st.cache_data(show_spinner=False)
def load_indiana_geojson() -> dict[str, Any]:
    shp_zip = DATA_RAW / "cb_2024_us_county_5m.zip"
    gdf = gpd.read_file(f"zip://{shp_zip}")
    gdf = gdf[gdf["STATEFP"] == "18"].to_crs(epsg=4326).copy()
    gdf["county_fips"] = gdf["GEOID"].astype(str).str.zfill(5)
    geojson = json.loads(gdf[["county_fips", "geometry"]].to_json())
    for feat in geojson["features"]:
        feat["id"] = feat["properties"]["county_fips"]
    return geojson


@st.cache_resource(show_spinner="Loading hybrid BM25 + ONNX retrieval index...")
def load_pipeline(use_llm: bool) -> AgingHoosiersPipeline:
    pipe = AgingHoosiersPipeline(use_llm=use_llm)
    pipe.retriever.load()
    return pipe


def build_choropleth(county_df: pd.DataFrame, geojson: dict[str, Any], metric_name: str, selected_county: str) -> go.Figure:
    cfg = METRIC_CONFIG[metric_name]
    col = cfg["col"]

    hover = []
    for _, r in county_df.iterrows():
        aide_str = f"{r['aide_hprd']:.2f} HPRD" if pd.notna(r["aide_hprd"]) else "No CMS NH"
        hover.append(
            f"<b>{r['county_name']}</b> (Rank #{int(r['care_gap_rank'])}/92 — {r['risk_tier']})<br>"
            f"Care-Gap Index: <b>{r['care_gap_index']:.1f}</b> / 100<br>"
            f"80+ Pop: {int(r['pop_80_plus_2025']):,} (2025) → {int(r['pop_80_plus_2040']):,} (2040, <b>+{r['growth_80_pct']:.1f}%</b>)<br>"
            f"2040 80+ Share: {r['share_80_2040_pct']:.1f}%<br>"
            f"65+ Alone: {r['alone_65p_pct']:.1f}% | 65+ Poverty: {r['poverty_65p_pct']:.1f}%<br>"
            f"HH Aide Agencies: {int(r['hh_agencies_with_aide'])} | NH Facilities: {int(r['nh_facility_count'])}<br>"
            f"NH Beds / 1k 80+ (2040): {r['nh_beds_per_1k_80p_2040']:.1f} | PBJ Aide: {aide_str}<br>"
            f"Median HH Income: ${int(r['median_household_income']):,}"
        )

    fig = go.Figure(
        go.Choropleth(
            geojson=geojson,
            locations=county_df["county_fips"],
            z=county_df[col],
            colorscale=cfg["colorscale"],
            zmin=cfg["zmin"],
            zmax=cfg["zmax"],
            marker_line_color="white",
            marker_line_width=0.75,
            text=hover,
            hovertemplate="%{text}<extra></extra>",
            colorbar=dict(title=cfg["label"], thickness=14, len=0.78),
        )
    )

    sel = county_df[county_df["county_name"] == selected_county]
    if not sel.empty:
        fig.add_trace(
            go.Choropleth(
                geojson=geojson,
                locations=sel["county_fips"],
                z=[1],
                colorscale=[[0, "rgba(0,0,0,0)"], [1, "rgba(0,0,0,0)"]],
                showscale=False,
                marker_line_color="#0f172a",
                marker_line_width=2.6,
                hoverinfo="skip",
            )
        )

    fig.update_geos(
        fitbounds="locations",
        visible=False,
        projection_type="mercator",
        lataxis_range=[37.65, 41.88],
        lonaxis_range=[-88.25, -84.65],
    )
    fig.update_layout(
        margin=dict(l=0, r=0, t=8, b=0),
        height=600,
        paper_bgcolor="rgba(0,0,0,0)",
    )
    return fig


def build_projection_chart(proj_df: pd.DataFrame, county_name: str) -> go.Figure:
    sub = proj_df[proj_df["county_name"] == county_name].sort_values("year")
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=sub["year"],
            y=sub["pop_80_plus"],
            mode="lines+markers",
            name="80+ Population",
            line=dict(color="#9d174d", width=3),
            marker=dict(size=7),
            hovertemplate="<b>%{x}</b><br>80+ Pop: %{y:,}<extra></extra>",
        )
    )
    fig.update_layout(
        title=dict(text=f"{county_name}: Projected 80+ Population (2020–2050)", font=dict(size=13)),
        margin=dict(l=10, r=10, t=36, b=10),
        height=230,
        xaxis=dict(dtick=5, title=""),
        yaxis=dict(title="Residents 80+", tickformat=","),
        showlegend=False,
    )
    return fig


def build_benchmark_chart(bench_df: pd.DataFrame) -> go.Figure:
    sub = bench_df[bench_df["state_abbr"].isin(["IN", "MW", "US"])].copy()
    order = {"IN": 0, "MW": 1, "US": 2}
    sub["ord"] = sub["state_abbr"].map(order)
    sub = sub.sort_values("ord")
    labels = {"IN": "Indiana", "MW": "Midwest (12 States)", "US": "United States"}
    sub["label"] = sub["state_abbr"].map(labels)

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            name="Aides / 1k 80+ (BLS)",
            x=sub["label"],
            y=sub["aides_per_1k_80p_2025"].round(1),
            marker_color="#1d4ed8",
            text=sub["aides_per_1k_80p_2025"].round(1),
            textposition="outside",
        )
    )
    fig.add_trace(
        go.Bar(
            name="NH Beds / 1k 80+ (CMS)",
            x=sub["label"],
            y=sub["nh_beds_per_1k_80p_2025"].round(1),
            marker_color="#9d174d",
            text=sub["nh_beds_per_1k_80p_2025"].round(1),
            textposition="outside",
        )
    )
    fig.update_layout(
        title=dict(text="Indiana vs. Midwest & U.S. Supply Benchmarks (per 1k 80+)", font=dict(size=13)),
        barmode="group",
        margin=dict(l=10, r=10, t=36, b=10),
        height=245,
        yaxis=dict(title="Per 1,000 Residents 80+", range=[0, 340]),
        legend=dict(orientation="h", yanchor="bottom", y=-0.30, xanchor="center", x=0.5),
    )
    return fig


def load_traces(traces_path: Path = TRACES_PATH) -> pd.DataFrame:
    if not traces_path.exists():
        return pd.DataFrame()
    records = []
    for line in traces_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    if not records:
        return pd.DataFrame()
    return pd.DataFrame(records)


def render_assistant_message(msg: dict[str, Any]) -> None:
    route = msg.get("route", "policy")
    latency = msg.get("latency_ms", 0.0)
    provider = msg.get("provider", "deterministic")
    badge_cls = f"route-{route}"
    st.markdown(
        f'<span class="route-badge {badge_cls}">{route.upper()}</span>'
        f'<span class="meta-pill">⏱ {latency:.1f} ms</span>'
        f'<span class="meta-pill">⚙ {provider}</span>',
        unsafe_allow_html=True,
    )
    st.markdown(msg["answer"])

    citations = msg.get("citations", [])
    if citations:
        with st.expander(f"Sources & Citations ({len(citations)})", expanded=False):
            for c in citations:
                if c["kind"] == "sql":
                    st.markdown(f"**[{c['ref']}] {c['title']}** — Read-only DuckDB Mart Query")
                else:
                    pg = f", p. {c['page']}" if c.get("page") else ""
                    sec = f" — *{c['section']}*{pg}" if c.get("section") else ""
                    url = c.get("source_url") or ""
                    cid = c.get("chunk_id") or ""
                    st.markdown(f"**[{c['ref']}] [{c['title']}]({url})**{sec} (`{cid}`)")

    if msg.get("sql"):
        with st.expander(f"Validated SQL & Query Results ({msg.get('sql_row_count', 0)} rows)", expanded=False):
            st.code(msg["sql"], language="sql")
            rows = msg.get("sql_rows") or []
            if rows:
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


def main() -> None:
    data = load_mart_data()
    county_df = data["county"]
    proj_df = data["proj"]
    bench_df = data["bench"]
    geojson = load_indiana_geojson()

    has_live_key = bool(os.getenv("XAI_API_KEY") or os.getenv("OPENAI_API_KEY"))

    with st.sidebar:
        st.title("Aging Hoosiers")
        st.caption("Indiana County Eldercare Care-Gap Map & Grounded GenAI Assistant")
        st.divider()

        st.subheader("Assistant Settings")
        use_llm = st.toggle(
            "Enable Live LLM Mode",
            value=has_live_key,
            disabled=not has_live_key,
            help="Automatically enabled when XAI_API_KEY or OPENAI_API_KEY is set in the environment. Otherwise runs in deterministic offline mode.",
        )
        if has_live_key:
            st.success("API key detected in environment.")
        else:
            st.info("Running in **offline deterministic mode** (no API key required).")

        top_k = st.slider("Policy Chunks Retrieved (top-k)", min_value=3, max_value=8, value=5)

        st.divider()
        st.subheader("Care-Gap Index Pillars")
        st.markdown(
            "- **35%** Demographic Demand (80+ growth & 2040 share)\n"
            "- **20%** Social Vulnerability (65+ alone & poverty)\n"
            "- **35%** Care Supply Deficit (CMS HH, NH beds, PBJ HPRD)\n"
            "- **10%** Affordability Strain (inverse median income)"
        )
        st.caption(
            "Sources: STATS Indiana (IBRC), U.S. Census Vintage 2025 & ACS 2024 5-Yr, "
            "CMS Care Compare & PBJ 2026 Q2, BLS OEWS May 2025, Weldon Cooper V2026, "
            "Medicare.gov, Indiana FSSA PathWays & CICOA."
        )

    st.title("Who Will Care for Aging Hoosiers?")
    st.caption(
        "Indiana 92-county eldercare supply vs. demand analytics, inspired by the Wall Street Journal's "
        "series *The Economics of Growing Old* — backed by DuckDB, hybrid BM25+ONNX RAG, and AST-validated Text-to-SQL."
    )

    # Top KPI Strip
    st_proj = proj_df[proj_df["is_state"]]
    p20 = int(st_proj.loc[st_proj["year"] == 2020, "pop_80_plus"].iloc[0])
    p40 = int(st_proj.loc[st_proj["year"] == 2040, "pop_80_plus"].iloc[0])
    gr_20_40 = (p40 - p20) / p20 * 100.0

    in_row = bench_df.loc[bench_df["state_abbr"] == "IN"].iloc[0]
    mw_row = bench_df.loc[bench_df["state_abbr"] == "MW"].iloc[0]
    us_row = bench_df.loc[bench_df["state_abbr"] == "US"].iloc[0]
    gap_mw = (in_row["aides_per_1k_80p_2025"] - mw_row["aides_per_1k_80p_2025"]) / mw_row["aides_per_1k_80p_2025"] * 100.0
    gap_us = (in_row["aides_per_1k_80p_2025"] - us_row["aides_per_1k_80p_2025"]) / us_row["aides_per_1k_80p_2025"] * 100.0
    zero_nh = county_df[county_df["nh_facility_count"] == 0]["county_name"].str.replace(" County", "", regex=False).tolist()

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Indiana 80+ Growth (2020→2040)", f"+{gr_20_40:.1f}%", f"{p20/1000:.1f}K → {p40/1000:.1f}K residents")
    k2.metric(
        "Aide Supply vs. Midwest / U.S.",
        f"{in_row['aides_per_1k_80p_2025']:.1f} / 1k 80+",
        f"{gap_mw:.0f}% vs. MW | {gap_us:.0f}% vs. US",
        delta_color="inverse",
    )
    k3.metric("Indiana Counties Analyzed", f"{len(county_df)}", "100% CMS + Census + STATS IN")
    k4.metric("Zero-Nursing-Home Counties", f"{len(zero_nh)} Counties", " & ".join(zero_nh))

    tab_map, tab_chat, tab_traces = st.tabs(
        [
            "🗺️ Indiana Care-Gap Map & County Inspector",
            "💬 Ask the Map (RAG + Text-to-SQL)",
            "📊 Observability & Traces",
        ]
    )

    # ---------------- TAB 1: MAP & COUNTY INSPECTOR ----------------
    with tab_map:
        if "selected_county" not in st.session_state:
            st.session_state.selected_county = "Lake County"

        ctrl_col, preset_col = st.columns([1.0, 2.0])
        with ctrl_col:
            selected_metric = st.selectbox(
                "Map Metric",
                options=list(METRIC_CONFIG.keys()),
                index=0,
                key="map_metric_select",
            )
        with preset_col:
            st.caption("Quick-Inspect Featured Counties")
            p_cols = st.columns(len(PRESET_COUNTIES))
            for idx, (label, cname) in enumerate(PRESET_COUNTIES):
                if p_cols[idx].button(label, key=f"preset_{cname}", use_container_width=True):
                    st.session_state.selected_county = cname

        map_col, insp_col = st.columns([1.22, 1.0])

        with insp_col:
            all_counties = sorted(county_df["county_name"].tolist())
            cur_idx = all_counties.index(st.session_state.selected_county)
            chosen_county = st.selectbox(
                "Inspect Any Indiana County (92)",
                options=all_counties,
                index=cur_idx,
                key="county_dropdown",
            )
            st.session_state.selected_county = chosen_county

            row = county_df.loc[county_df["county_name"] == chosen_county].iloc[0]
            st.markdown(
                f"### {row['county_name']} — Rank **#{int(row['care_gap_rank'])} / 92** ({row['risk_tier']})"
            )
            r1c1, r1c2 = st.columns(2)
            r1c1.metric("Care-Gap Index", f"{row['care_gap_index']:.1f} / 100", f"Rank #{int(row['care_gap_rank'])} of 92")
            r1c2.metric("80+ Growth (2025→2040)", f"+{row['growth_80_pct']:.1f}%", f"{int(row['pop_80_plus_2040']):,} residents in 2040")
            r2c1, r2c2 = st.columns(2)
            r2c1.metric("Nursing Homes", f"{int(row['nh_facility_count'])} facilities", f"{row['nh_beds_per_1k_80p_2040']:.1f} beds / 1k 80+")
            aide_disp = f"{row['aide_hprd']:.2f} HPRD" if pd.notna(row["aide_hprd"]) else "No CMS NH"
            r2c2.metric("PBJ Aide Staffing", aide_disp, f"{int(row['hh_agencies_with_aide'])} home-health agencies")

            st.plotly_chart(build_projection_chart(proj_df, chosen_county), use_container_width=True)
            st.plotly_chart(build_benchmark_chart(bench_df), use_container_width=True)

        with map_col:
            fig_map = build_choropleth(county_df, geojson, selected_metric, st.session_state.selected_county)
            st.plotly_chart(fig_map, use_container_width=True)

        st.divider()
        st.subheader("All 92 Indiana Counties — Searchable Care-Gap Table")
        search_txt = st.text_input("Filter counties by name or risk tier", placeholder="e.g., Lake, Putnam, High Risk...")
        tbl = county_df[
            [
                "care_gap_rank",
                "county_name",
                "risk_tier",
                "care_gap_index",
                "pop_80_plus_2025",
                "pop_80_plus_2040",
                "growth_80_pct",
                "share_80_2040_pct",
                "alone_65p_pct",
                "poverty_65p_pct",
                "hh_agencies_with_aide",
                "nh_facility_count",
                "nh_beds_per_1k_80p_2040",
                "aide_hprd",
                "median_household_income",
            ]
        ].copy()
        if search_txt.strip():
            mask = tbl["county_name"].str.contains(search_txt.strip(), case=False, na=False) | tbl["risk_tier"].str.contains(
                search_txt.strip(), case=False, na=False
            )
            tbl = tbl[mask]
        st.dataframe(tbl, use_container_width=True, hide_index=True, height=360)

    # ---------------- TAB 2: ASK THE MAP CHAT ----------------
    with tab_chat:
        st.subheader("Ask the Map — Grounded Indiana Eldercare & Policy Assistant")
        st.caption(
            "Automatically routes questions to read-only DuckDB Text-to-SQL (numeric), hybrid BM25+ONNX Medicare/PathWays RAG (policy), "
            "both (hybrid), or safety refusal (out_of_scope)."
        )

        if "messages" not in st.session_state:
            st.session_state.messages = []

        sp_cols = st.columns(len(STARTER_PROMPTS))
        queued_prompt: str | None = None
        for idx, (btn_label, prompt_text) in enumerate(STARTER_PROMPTS):
            if sp_cols[idx].button(btn_label, key=f"starter_{idx}", use_container_width=True):
                queued_prompt = prompt_text

        for msg in st.session_state.messages:
            with st.chat_message(msg["role"]):
                if msg["role"] == "user":
                    st.markdown(msg["content"])
                else:
                    render_assistant_message(msg)

        user_input = st.chat_input("Ask about any Indiana county, care-gap metrics, Medicare, or Indiana PathWays...")
        active_prompt = queued_prompt or user_input

        if active_prompt:
            st.session_state.messages.append({"role": "user", "content": active_prompt})
            with st.chat_message("user"):
                st.markdown(active_prompt)

            pipeline = load_pipeline(use_llm=use_llm)
            resp = pipeline.ask(active_prompt, top_k=top_k)
            assistant_payload = {
                "role": "assistant",
                "route": resp.route,
                "latency_ms": resp.trace.latency_ms,
                "provider": resp.trace.provider,
                "answer": resp.answer,
                "citations": [
                    {
                        "ref": c.ref,
                        "kind": c.kind,
                        "title": c.title,
                        "source_url": c.source_url,
                        "chunk_id": c.chunk_id,
                        "section": c.section,
                        "page": c.page,
                    }
                    for c in resp.citations
                ],
                "sql": resp.sql,
                "sql_rows": resp.sql_rows,
                "sql_row_count": len(resp.sql_rows),
            }
            st.session_state.messages.append(assistant_payload)
            with st.chat_message("assistant"):
                render_assistant_message(assistant_payload)

    # ---------------- TAB 3: OBSERVABILITY & TRACES ----------------
    with tab_traces:
        st.subheader("Pipeline Observability & Structured Traces")
        traces_df = load_traces()
        if traces_df.empty:
            st.info("No traces logged yet. Ask a question in the **Ask the Map** tab to populate outputs/traces.jsonl.")
        else:
            t1, t2, t3, t4 = st.columns(4)
            t1.metric("Total Queries", f"{len(traces_df):,}")
            t2.metric("Median Latency", f"{traces_df['latency_ms'].median():.1f} ms")
            t3.metric("Guardrail Refusals", f"{int(traces_df['refused'].sum())}")
            t4.metric(
                "Avg Citations / Answer",
                f"{traces_df.loc[~traces_df['refused'], 'citations_count'].mean():.1f}"
                if (~traces_df["refused"]).any()
                else "0.0",
            )

            route_counts = traces_df["route"].value_counts().reset_index()
            route_counts.columns = ["route", "count"]
            fig_routes = px.bar(
                route_counts,
                x="route",
                y="count",
                color="route",
                title="Query Route Distribution",
                height=260,
            )
            fig_routes.update_layout(showlegend=False, margin=dict(l=10, r=10, t=36, b=10))
            st.plotly_chart(fig_routes, use_container_width=True)

            cols = [
                c
                for c in [
                    "timestamp",
                    "route",
                    "query",
                    "latency_ms",
                    "sql_row_count",
                    "citations_count",
                    "refused",
                    "provider",
                ]
                if c in traces_df.columns
            ]
            st.dataframe(traces_df[cols].iloc[::-1], use_container_width=True, hide_index=True)


if __name__ == "__main__":
    main()
