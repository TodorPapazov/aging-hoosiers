"""Ingest Census Vintage 2025 county age-sex estimates and ACS 2024 5-year vulnerability tables."""
from __future__ import annotations
import duckdb
from aging_hoosiers.config import DATA_PROCESSED, DATA_RAW


def main() -> None:
    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()

    # 1. Census Vintage 2025 county age-sex estimates (YEAR=1 is Apr 2020 base, YEAR=7 is Jul 2025)
    cc_path = (DATA_RAW / "cc-est2025-agesex-all.csv").as_posix()
    out_cc = (DATA_PROCESSED / "census_county_baseline.parquet").as_posix()
    con.execute(f"""
        COPY (
            SELECT
                LPAD(CAST(STATE AS VARCHAR), 2, '0') AS state_fips,
                LPAD(CAST(STATE AS VARCHAR), 2, '0') || LPAD(CAST(COUNTY AS VARCHAR), 3, '0') AS county_fips,
                STNAME AS state_name,
                CTYNAME AS county_name,
                CASE YEAR WHEN 1 THEN 2020 WHEN 7 THEN 2025 END AS year,
                CAST(POPESTIMATE AS BIGINT) AS pop_total,
                CAST(AGE65PLUS_TOT AS BIGINT) AS pop_65_plus,
                CAST(AGE8084_TOT AS BIGINT) AS pop_80_84,
                CAST(AGE85PLUS_TOT AS BIGINT) AS pop_85_plus,
                CAST(AGE8084_TOT AS BIGINT) + CAST(AGE85PLUS_TOT AS BIGINT) AS pop_80_plus,
                CAST(MEDIAN_AGE_TOT AS DOUBLE) AS median_age
            FROM read_csv_auto('{cc_path}', encoding='latin-1')
            WHERE YEAR IN (1, 7)
        ) TO '{out_cc}' (FORMAT PARQUET)
    """)
    n_cc = con.execute(f"SELECT COUNT(*), COUNT(DISTINCT county_fips) FROM read_parquet('{out_cc}')").fetchone()
    print(f"[ok] census_county_baseline.parquet: {n_cc[0]:,} rows, {n_cc[1]:,} counties")

    # 2. ACS 2024 5-year county vulnerability (65+ living alone, 65+ poverty, median household income)
    geos_path = (DATA_RAW / "Geos20245YR.txt").as_posix()
    b09020_path = (DATA_RAW / "acsdt5y2024-b09020.dat").as_posix()
    b17001_path = (DATA_RAW / "acsdt5y2024-b17001.dat").as_posix()
    b19013_path = (DATA_RAW / "acsdt5y2024-b19013.dat").as_posix()
    out_acs = (DATA_PROCESSED / "acs_county_vulnerability.parquet").as_posix()

    con.execute(f"""
        COPY (
            WITH geos AS (
                SELECT
                    GEO_ID,
                    STUSAB AS state_abbr,
                    LPAD(CAST(STATE AS VARCHAR), 2, '0') AS state_fips,
                    LPAD(CAST(STATE AS VARCHAR), 2, '0') || LPAD(CAST(COUNTY AS VARCHAR), 3, '0') AS county_fips,
                    NAME AS county_name_full
                FROM read_csv(
                    '{geos_path}',
                    delim='|',
                    header=true,
                    all_varchar=true,
                    ignore_errors=true
                )
                WHERE SUMLEVEL = '050' AND COMPONENT = '00' AND STATE != '72'
            ),
            b09 AS (
                SELECT
                    GEO_ID,
                    TRY_CAST(B09020_E001 AS BIGINT) AS acs_pop_65_plus,
                    TRY_CAST(B09020_E015 AS BIGINT) + TRY_CAST(B09020_E018 AS BIGINT) AS pop_65_plus_living_alone
                FROM read_csv('{b09020_path}', delim='|', header=true, all_varchar=true)
            ),
            b17 AS (
                SELECT
                    GEO_ID,
                    TRY_CAST(B17001_E015 AS BIGINT) + TRY_CAST(B17001_E016 AS BIGINT)
                        + TRY_CAST(B17001_E029 AS BIGINT) + TRY_CAST(B17001_E030 AS BIGINT) AS pop_65_plus_below_poverty,
                    TRY_CAST(B17001_E044 AS BIGINT) + TRY_CAST(B17001_E045 AS BIGINT)
                        + TRY_CAST(B17001_E058 AS BIGINT) + TRY_CAST(B17001_E059 AS BIGINT) AS pop_65_plus_above_poverty
                FROM read_csv('{b17001_path}', delim='|', header=true, all_varchar=true)
            ),
            b19 AS (
                SELECT
                    GEO_ID,
                    CASE WHEN TRY_CAST(B19013_E001 AS BIGINT) > 0 THEN TRY_CAST(B19013_E001 AS BIGINT) END AS median_household_income
                FROM read_csv('{b19013_path}', delim='|', header=true, all_varchar=true)
            )
            SELECT
                g.state_fips,
                g.state_abbr,
                g.county_fips,
                g.county_name_full,
                b09.acs_pop_65_plus,
                b09.pop_65_plus_living_alone,
                CASE WHEN b09.acs_pop_65_plus > 0
                     THEN b09.pop_65_plus_living_alone * 1.0 / b09.acs_pop_65_plus END AS pct_65_plus_living_alone,
                b17.pop_65_plus_below_poverty,
                (b17.pop_65_plus_below_poverty + b17.pop_65_plus_above_poverty) AS pop_65_plus_poverty_universe,
                CASE WHEN (b17.pop_65_plus_below_poverty + b17.pop_65_plus_above_poverty) > 0
                     THEN b17.pop_65_plus_below_poverty * 1.0 / (b17.pop_65_plus_below_poverty + b17.pop_65_plus_above_poverty) END AS pct_65_plus_poverty,
                b19.median_household_income
            FROM geos g
            LEFT JOIN b09 ON g.GEO_ID = b09.GEO_ID
            LEFT JOIN b17 ON g.GEO_ID = b17.GEO_ID
            LEFT JOIN b19 ON g.GEO_ID = b19.GEO_ID
        ) TO '{out_acs}' (FORMAT PARQUET)
    """)
    n_acs = con.execute(f"SELECT COUNT(*), SUM(CASE WHEN state_fips='18' THEN 1 ELSE 0 END) FROM read_parquet('{out_acs}')").fetchone()
    print(f"[ok] acs_county_vulnerability.parquet: {n_acs[0]:,} US counties ({n_acs[1]} in Indiana)")


if __name__ == "__main__":
    main()
