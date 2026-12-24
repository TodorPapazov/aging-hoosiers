"""Generate publication-quality static PNG and interactive HTML maps for Indiana's 92 counties."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import geopandas as gpd
import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from aging_hoosiers.config import MART_DB, OUTPUTS_DIR, DATA_RAW


def load_indiana_geodata() -> gpd.GeoDataFrame:
    shp_zip = DATA_RAW / "cb_2024_us_county_5m.zip"
    gdf = gpd.read_file(f"zip://{shp_zip}")
    gdf = gdf[gdf["STATEFP"] == "18"].copy()
    gdf["county_fips"] = gdf["GEOID"].astype(str).str.zfill(5)

    con = duckdb.connect(str(MART_DB), read_only=True)
    df = con.execute("SELECT * FROM mart_indiana_county_care_gap").df()
    st = con.execute(
        """
        SELECT
            MAX(CASE WHEN year = 2020 THEN pop_80_plus END) AS p20,
            MAX(CASE WHEN year = 2025 THEN pop_80_plus END) AS p25,
            MAX(CASE WHEN year = 2040 THEN pop_80_plus END) AS p40
        FROM mart_county_projections WHERE is_state
        """
    ).fetchone()
    con.close()

    merged = gdf.merge(df, on="county_fips", how="inner")
    assert len(merged) == 92, f"Expected 92 Indiana counties, got {len(merged)}"
    merged["growth_80_pct"] = merged["growth_80_plus_2025_2040"] * 100.0
    merged["short_name"] = merged["county_name"].str.replace(" County", "", regex=False)
    merged.attrs["state_80p"] = {"p20": int(st[0]), "p25": int(st[1]), "p40": int(st[2])}
    return merged


def build_static_png(gdf: gpd.GeoDataFrame, out_path: Path) -> Path:
    # Project to Indiana State Plane / NAD83 UTM Zone 16N (EPSG:26916) for crisp, undistorted shape
    proj = gdf.to_crs(epsg=26916)
    proj["rep_pt"] = proj.geometry.representative_point()

    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "axes.edgecolor": "#cbd5e1",
            "figure.facecolor": "#ffffff",
            "axes.facecolor": "#ffffff",
        }
    )

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.5, 9.8), dpi=240)
    fig.subplots_adjust(left=0.04, right=0.96, top=0.83, bottom=0.11, wspace=0.10)

    # Panel 1: Projected 80+ Population Growth (2025 -> 2040, %)
    vmin1, vmax1 = 25.0, 105.0
    proj.plot(
        column="growth_80_pct",
        ax=ax1,
        cmap="YlOrRd",
        vmin=vmin1,
        vmax=vmax1,
        edgecolor="#ffffff",
        linewidth=0.65,
        legend=True,
        legend_kwds={
            "orientation": "horizontal",
            "shrink": 0.72,
            "pad": 0.03,
            "aspect": 28,
            "label": "Projected 80+ Population Growth, 2025 → 2040 (%)",
        },
    )
    ax1.set_title(
        "A. Projected 80+ Population Surge (2025 → 2040)",
        fontsize=13.5,
        fontweight="bold",
        color="#0f172a",
        pad=10,
    )
    ax1.axis("off")

    # Panel 2: County Care-Gap Index (0-100)
    vmin2, vmax2 = 25.0, 75.0
    proj.plot(
        column="care_gap_index",
        ax=ax2,
        cmap="RdPu",
        vmin=vmin2,
        vmax=vmax2,
        edgecolor="#ffffff",
        linewidth=0.65,
        legend=True,
        legend_kwds={
            "orientation": "horizontal",
            "shrink": 0.72,
            "pad": 0.03,
            "aspect": 28,
            "label": "County Care-Gap Index (0 = Lower Risk, 100 = Highest Strain)",
        },
    )
    ax2.set_title(
        "B. Composite County Care-Gap Index (92 Counties)",
        fontsize=13.5,
        fontweight="bold",
        color="#0f172a",
        pad=10,
    )
    ax2.axis("off")

    # Highlight borders for key callout counties on Panel 2
    callout_right = {
        "Lake": ("#1 Lake (71.9)", (-52, 22)),
        "LaPorte": ("#3 LaPorte (69.0)", (52, 26)),
        "Steuben": ("#5 Steuben (66.7)", (38, 18)),
        "Parke": ("#9 Parke (64.9, 0 NH)", (-78, -6)),
        "Marion": ("#11 Marion (64.1)", (58, 14)),
        "Putnam": ("#88 Putnam / WSJ (32.2)", (-85, -34)),
        "Harrison": ("#4 Harrison (68.8)", (52, -16)),
        "Spencer": ("#2 Spencer (69.0)", (-66, -24)),
    }

    callout_left = {
        "Hamilton": ("Hamilton (+106%)", (54, 16)),
        "Porter": ("Porter (+87%)", (44, 26)),
        "Brown": ("Brown (+82%, 10% 80+)", (56, -12)),
        "Steuben": ("Steuben (+80%)", (38, 18)),
        "Marion": ("Marion (+66%)", (-66, 6)),
        "Lake": ("Lake (+65%)", (-58, 2)),
    }

    def annotate_counties(ax, callouts: dict[str, tuple[str, tuple[int, int]]]) -> None:
        sub = proj[proj["short_name"].isin(callouts.keys())]
        sub.boundary.plot(ax=ax, edgecolor="#0f172a", linewidth=1.35)
        for _, row in sub.iterrows():
            name = row["short_name"]
            label, offset = callouts[name]
            pt = row["rep_pt"]
            ax.annotate(
                label,
                xy=(pt.x, pt.y),
                xytext=offset,
                textcoords="offset points",
                fontsize=8.3,
                fontweight="bold",
                color="#0f172a",
                ha="center",
                va="center",
                bbox=dict(
                    boxstyle="round,pad=0.25",
                    facecolor="#ffffff",
                    edgecolor="#475569",
                    alpha=0.92,
                    linewidth=0.8,
                ),
                arrowprops=dict(
                    arrowstyle="-",
                    color="#334155",
                    linewidth=0.9,
                    shrinkA=2,
                    shrinkB=2,
                ),
                zorder=10,
            )

    annotate_counties(ax1, callout_left)
    annotate_counties(ax2, callout_right)

    # Header & subtitle with real verified numbers
    st = gdf.attrs["state_80p"]
    gr_20_40 = (st["p40"] - st["p20"]) / st["p20"] * 100.0
    gr_25_40 = (st["p40"] - st["p25"]) / st["p25"] * 100.0
    fig.suptitle(
        "Who Will Care for Aging Hoosiers? Indiana County Eldercare Demand & Care-Gap Map",
        fontsize=17.5,
        fontweight="bold",
        color="#0f172a",
        y=0.955,
    )
    fig.text(
        0.5,
        0.892,
        (
            f"Indiana's 80+ population is projected to surge +{gr_20_40:.1f}% from 2020 to 2040 "
            f"({st['p20']:,} → {st['p40']:,}; +{gr_25_40:.1f}% from 2025).\n"
            "Meanwhile, Indiana trails the Midwest in home-care aides per 1,000 residents 80+ (199 vs. 248) "
            "and nursing-home aide staffing (2.27 vs. 2.49 HPRD)."
        ),
        ha="center",
        va="center",
        fontsize=10.5,
        color="#334155",
        linespacing=1.35,
    )

    # Footer / methodology & sources
    fig.text(
        0.5,
        0.032,
        (
            "Care-Gap Index (0–100): Weighted percentile rank across 4 pillars — Demographic Demand (35%: 80+ growth 2025–2040, 2040 80+ share), "
            "Social Vulnerability (20%: 65+ living alone, 65+ poverty),\n"
            "Care Supply Deficit (35%: CMS home-health aide agencies & nursing-home beds per 1k 80+ in 2040, PBJ aide HPRD), and Affordability Strain (10%: inverse median household income).\n"
            "Sources: STATS Indiana (IBRC) County Projections; U.S. Census Vintage 2025 & ACS 2024 5-Year; CMS Care Compare (Oct/Nov 2026) & PBJ 2026 Q2; BLS OEWS May 2025."
        ),
        ha="center",
        va="center",
        fontsize=8.0,
        color="#475569",
        linespacing=1.35,
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=240)
    plt.close(fig)
    print(f"[ok] Saved static map -> {out_path}")
    return out_path


def build_interactive_html(gdf: gpd.GeoDataFrame, out_path: Path) -> Path:
    gdf_wgs = gdf.to_crs(epsg=4326)
    geojson = json.loads(gdf_wgs[["county_fips", "geometry"]].to_json())
    for feat in geojson["features"]:
        feat["id"] = feat["properties"]["county_fips"]

    hover = []
    for _, r in gdf_wgs.iterrows():
        aide_str = f"{r['aide_hprd']:.2f} HPRD" if pd.notna(r["aide_hprd"]) else "No CMS NH"
        hover.append(
            f"<b>{r['county_name']}</b> (Rank #{int(r['care_gap_rank'])} / 92 — {r['risk_tier']})<br>"
            f"Care-Gap Index: <b>{r['care_gap_index']:.1f}</b> / 100<br>"
            f"80+ Pop: {int(r['pop_80_plus_2025']):,} (2025) → {int(r['pop_80_plus_2040']):,} (2040, <b>+{r['growth_80_pct']:.1f}%</b>)<br>"
            f"2040 80+ Share: {r['share_80_plus_2040']*100:.1f}%<br>"
            f"65+ Living Alone: {r['pct_65_plus_living_alone']*100:.1f}% | 65+ Poverty: {r['pct_65_plus_poverty']*100:.1f}%<br>"
            f"Home Health Aide Agencies: {int(r['hh_agencies_with_aide'])} | Nursing Homes: {int(r['nh_facility_count'])}<br>"
            f"NH Beds / 1k 80+ (2040): {r['nh_beds_per_1k_80p_2040']:.1f} | PBJ Aide Staffing: {aide_str}<br>"
            f"Median HH Income: ${int(r['median_household_income']):,}"
        )

    fig = make_subplots(
        rows=1,
        cols=2,
        specs=[[{"type": "choropleth"}, {"type": "choropleth"}]],
        subplot_titles=(
            "Projected 80+ Population Growth (2025 → 2040, %)",
            "Composite County Care-Gap Index (0–100)",
        ),
        horizontal_spacing=0.04,
    )

    fig.add_trace(
        go.Choropleth(
            geojson=geojson,
            locations=gdf_wgs["county_fips"],
            z=gdf_wgs["growth_80_pct"].round(1),
            colorscale="YlOrRd",
            zmin=25,
            zmax=105,
            marker_line_color="white",
            marker_line_width=0.7,
            text=hover,
            hovertemplate="%{text}<extra></extra>",
            colorbar=dict(title="80+ Growth %", x=0.46, len=0.75, thickness=14),
        ),
        row=1,
        col=1,
    )

    fig.add_trace(
        go.Choropleth(
            geojson=geojson,
            locations=gdf_wgs["county_fips"],
            z=gdf_wgs["care_gap_index"].round(1),
            colorscale="RdPu",
            zmin=25,
            zmax=75,
            marker_line_color="white",
            marker_line_width=0.7,
            text=hover,
            hovertemplate="%{text}<extra></extra>",
            colorbar=dict(title="Care-Gap Index", x=0.98, len=0.75, thickness=14),
        ),
        row=1,
        col=2,
    )

    fig.update_geos(fitbounds="locations", visible=False)
    fig.update_layout(
        title=dict(
            text="Who Will Care for Aging Hoosiers? — Interactive Indiana County Care-Gap Map (2025 → 2040)",
            x=0.5,
            font=dict(size=20, color="#0f172a"),
        ),
        margin=dict(l=10, r=10, t=75, b=20),
        height=760,
        paper_bgcolor="#ffffff",
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.write_html(str(out_path), include_plotlyjs="cdn")
    print(f"[ok] Saved interactive map -> {out_path}")
    return out_path


def main() -> None:
    gdf = load_indiana_geodata()
    build_static_png(gdf, OUTPUTS_DIR / "indiana_care_gap_map.png")
    build_interactive_html(gdf, OUTPUTS_DIR / "indiana_care_gap_map.html")


if __name__ == "__main__":
    main()
