"""Automated data quality & domain integrity tests for the Aging Hoosiers DuckDB mart."""

from __future__ import annotations


from pathlib import Path

import duckdb
import pytest

pytestmark = pytest.mark.requires_full_data

MART_PATH = Path(__file__).resolve().parents[1] / "data" / "mart" / "care_gap.duckdb"


@pytest.fixture(scope="module")
def con() -> duckdb.DuckDBPyConnection:
    assert MART_PATH.exists(), f"DuckDB mart missing at {MART_PATH}"
    conn = duckdb.connect(str(MART_PATH), read_only=True)
    yield conn
    conn.close()


def test_all_92_indiana_counties_present(con: duckdb.DuckDBPyConnection) -> None:
    count, distinct_fips = con.execute(
        "SELECT COUNT(*), COUNT(DISTINCT county_fips) FROM mart_indiana_county_care_gap"
    ).fetchone()
    assert count == 92
    assert distinct_fips == 92


def test_zero_null_identifiers_and_core_metrics(con: duckdb.DuckDBPyConnection) -> None:
    nulls = con.execute(
        """
        SELECT
            SUM(CASE WHEN county_fips IS NULL OR LENGTH(county_fips) != 5 THEN 1 ELSE 0 END),
            SUM(CASE WHEN county_name IS NULL OR TRIM(county_name) = '' THEN 1 ELSE 0 END),
            SUM(CASE WHEN pop_80_plus_2025 IS NULL OR pop_80_plus_2040 IS NULL THEN 1 ELSE 0 END),
            SUM(CASE WHEN care_gap_index IS NULL OR care_gap_rank IS NULL THEN 1 ELSE 0 END),
            SUM(CASE WHEN pct_65_plus_living_alone IS NULL OR pct_65_plus_poverty IS NULL THEN 1 ELSE 0 END),
            SUM(CASE WHEN median_household_income IS NULL THEN 1 ELSE 0 END)
        FROM mart_indiana_county_care_gap
        """
    ).fetchone()
    assert all(n == 0 for n in nulls), f"Unexpected nulls found: {nulls}"


def test_non_negative_counts_and_rates(con: duckdb.DuckDBPyConnection) -> None:
    bad = con.execute(
        """
        SELECT COUNT(*) FROM mart_indiana_county_care_gap
        WHERE pop_total_2025 <= 0
           OR pop_80_plus_2025 <= 0
           OR pop_80_plus_2040 <= 0
           OR pct_65_plus_living_alone < 0 OR pct_65_plus_living_alone > 1
           OR pct_65_plus_poverty < 0 OR pct_65_plus_poverty > 1
           OR hh_agencies_serving < 0
           OR hh_agencies_with_aide < 0
           OR nh_facility_count < 0
           OR nh_certified_beds < 0
           OR nh_beds_per_1k_80p_2040 < 0
           OR median_household_income <= 0
        """
    ).fetchone()[0]
    assert bad == 0


def test_index_bounds_and_ranks(con: duckdb.DuckDBPyConnection) -> None:
    min_idx, max_idx, min_rnk, max_rnk, distinct_rnk = con.execute(
        """
        SELECT
            MIN(care_gap_index), MAX(care_gap_index),
            MIN(care_gap_rank), MAX(care_gap_rank),
            COUNT(DISTINCT care_gap_rank)
        FROM mart_indiana_county_care_gap
        """
    ).fetchone()
    assert 0.0 <= min_idx <= max_idx <= 100.0
    assert min_rnk == 1
    assert max_rnk == 92
    assert distinct_rnk == 92


def test_statewide_2040_80_plus_matches_ibrc_headline(con: duckdb.DuckDBPyConnection) -> None:
    """STATS Indiana / IBRC projects ~73% statewide 80+ growth from 2020 to 2040."""
    p20, p40 = con.execute(
        """
        SELECT
            MAX(CASE WHEN year = 2020 THEN pop_80_plus END),
            MAX(CASE WHEN year = 2040 THEN pop_80_plus END)
        FROM mart_county_projections
        WHERE is_state
        """
    ).fetchone()
    growth_pct = (p40 - p20) / p20 * 100.0
    assert 70.0 <= growth_pct <= 76.0, f"Unexpected 2020->2040 80+ growth: {growth_pct:.2f}%"


def test_projection_panel_completeness(con: duckdb.DuckDBPyConnection) -> None:
    rows, counties, years = con.execute(
        """
        SELECT
            COUNT(*),
            COUNT(DISTINCT CASE WHEN NOT is_state THEN county_fips END),
            COUNT(DISTINCT year)
        FROM mart_county_projections
        """
    ).fetchone()
    assert counties == 92
    assert years == 7  # 2020..2050 in 5-year intervals
    assert rows == 93 * 7


def test_clean_joins_across_cms_census_and_stats_indiana(con: duckdb.DuckDBPyConnection) -> None:
    hh_covered, nh_covered, census_covered = con.execute(
        """
        SELECT
            SUM(CASE WHEN hh_agencies_serving > 0 THEN 1 ELSE 0 END),
            SUM(CASE WHEN nh_facility_count > 0 THEN 1 ELSE 0 END),
            SUM(CASE WHEN census_pop_80_plus_2025 > 0 THEN 1 ELSE 0 END)
        FROM mart_indiana_county_care_gap
        """
    ).fetchone()
    assert hh_covered == 92, "Every Indiana county should have at least 1 Home Health agency serving its ZIPs"
    assert nh_covered >= 90, "At least 90 Indiana counties have CMS-certified nursing homes"
    assert census_covered == 92, "Every Indiana county should match Census Vintage 2025"


def test_state_and_metro_benchmarks_populated(con: duckdb.DuckDBPyConnection) -> None:
    st_rows = con.execute("SELECT COUNT(*) FROM mart_state_benchmarks").fetchone()[0]
    in_mw_us = con.execute(
        "SELECT COUNT(*) FROM mart_state_benchmarks WHERE state_abbr IN ('IN', 'MW', 'US')"
    ).fetchone()[0]
    metro_rows = con.execute("SELECT COUNT(*) FROM mart_indiana_metro_workforce").fetchone()[0]
    assert st_rows == 53  # 50 states + DC + Midwest + US
    assert in_mw_us == 3
    assert metro_rows >= 15
