"""Ingest CMS Care Compare Home Health, Nursing Home Provider Info, and PBJ 2026Q2 Daily Staffing."""
from __future__ import annotations
import duckdb
from aging_hoosiers.config import DATA_PROCESSED, DATA_RAW


def main() -> None:
    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()

    zcta_path = (DATA_RAW / "tab20_zcta520_county20_natl.txt").as_posix()
    hh_prov_path = (DATA_RAW / "HH_Provider_Oct2026.csv").as_posix()
    hh_zip_path = (DATA_RAW / "HH_Zip_Oct2026.csv").as_posix()
    nh_path = (DATA_RAW / "NH_ProviderInfo_Nov2026.csv").as_posix()
    pbj_path = (DATA_RAW / "PBJ_dailynursestaffing_CY2026Q2.csv").as_posix()
    geos_path = (DATA_RAW / "Geos20245YR.txt").as_posix()

    # 1. Home Health agencies mapped to counties via Census 2020 ZCTA-to-County relationship
    out_hh = (DATA_PROCESSED / "cms_home_health_county.parquet").as_posix()
    con.execute(rf"""
        COPY (
            WITH zcta_county AS (
                SELECT DISTINCT
                    LPAD(TRIM(GEOID_ZCTA5_20), 5, '0') AS zip5,
                    LPAD(TRIM(GEOID_COUNTY_20), 5, '0') AS county_fips
                FROM read_csv('{zcta_path}', delim='|', header=true, all_varchar=true)
                WHERE GEOID_ZCTA5_20 IS NOT NULL AND TRIM(GEOID_ZCTA5_20) != ''
                  AND GEOID_COUNTY_20 IS NOT NULL AND TRIM(GEOID_COUNTY_20) != ''
            ),
            hh_prov AS (
                SELECT
                    TRIM("CMS Certification Number (CCN)") AS ccn,
                    TRIM("State") AS state_abbr,
                    TRIM("Offers Home Health Aide Services") AS offers_aide,
                    TRY_CAST(TRIM("Quality of patient care star rating") AS DOUBLE) AS star_rating
                FROM read_csv('{hh_prov_path}', header=true, all_varchar=true, ignore_errors=true)
            ),
            hh_zip AS (
                SELECT
                    TRIM("CMS Certification Number (CCN)") AS ccn,
                    LPAD(TRIM("ZIP Code"), 5, '0') AS zip5
                FROM read_csv('{hh_zip_path}', header=true, all_varchar=true, ignore_errors=true)
            ),
            county_agencies AS (
                SELECT DISTINCT
                    zc.county_fips,
                    hz.ccn,
                    hp.offers_aide,
                    hp.star_rating
                FROM hh_zip hz
                JOIN zcta_county zc ON hz.zip5 = zc.zip5
                JOIN hh_prov hp ON hz.ccn = hp.ccn
            )
            SELECT
                county_fips,
                SUBSTR(county_fips, 1, 2) AS state_fips,
                COUNT(DISTINCT ccn) AS hh_agencies_serving,
                COUNT(DISTINCT CASE WHEN UPPER(offers_aide) = 'YES' THEN ccn END) AS hh_agencies_with_aide,
                AVG(star_rating) AS hh_avg_star_rating,
                COUNT(DISTINCT CASE WHEN star_rating >= 4.0 THEN ccn END) AS hh_high_rated_agencies
            FROM county_agencies
            GROUP BY county_fips
        ) TO '{out_hh}' (FORMAT PARQUET)
    """)
    n_hh = con.execute(f"SELECT COUNT(*), SUM(CASE WHEN state_fips='18' THEN 1 ELSE 0 END) FROM read_parquet('{out_hh}')").fetchone()
    print(f"[ok] cms_home_health_county.parquet: {n_hh[0]:,} counties ({n_hh[1]} in Indiana)")

    # 2. Nursing Home Provider Information aggregated to county
    out_nh = (DATA_PROCESSED / "cms_nursing_home_county.parquet").as_posix()
    con.execute(rf"""
        COPY (
            WITH geos AS (
                SELECT
                    STUSAB AS state_abbr,
                    LPAD(CAST(STATE AS VARCHAR), 2, '0') || LPAD(CAST(COUNTY AS VARCHAR), 3, '0') AS county_fips,
                    LOWER(REGEXP_REPLACE(SPLIT_PART(NAME, ',', 1), 's+(county|parish|borough|census area|municipality)$', '', 'i')) AS county_key
                FROM read_csv('{geos_path}', delim='|', header=true, all_varchar=true, ignore_errors=true)
                WHERE SUMLEVEL = '050' AND COMPONENT = '00' AND STATE != '72'
            ),
            zcta_primary AS (
                SELECT zip5, county_fips
                FROM (
                    SELECT
                        LPAD(TRIM(GEOID_ZCTA5_20), 5, '0') AS zip5,
                        LPAD(TRIM(GEOID_COUNTY_20), 5, '0') AS county_fips,
                        ROW_NUMBER() OVER (
                            PARTITION BY LPAD(TRIM(GEOID_ZCTA5_20), 5, '0')
                            ORDER BY TRY_CAST(AREALAND_PART AS BIGINT) DESC NULLS LAST
                        ) AS rn
                    FROM read_csv('{zcta_path}', delim='|', header=true, all_varchar=true)
                    WHERE TRIM(GEOID_ZCTA5_20) != '' AND TRIM(GEOID_COUNTY_20) != ''
                )
                WHERE rn = 1
            ),
            nh_raw AS (
                SELECT
                    TRIM("CMS Certification Number (CCN)") AS ccn,
                    TRIM("State") AS state_abbr,
                    LOWER(REGEXP_REPLACE(TRIM("County/Parish"), 's+(county|parish|borough)$', '', 'i')) AS county_key,
                    LPAD(SUBSTR(TRIM("ZIP Code"), 1, 5), 5, '0') AS zip5,
                    TRY_CAST(TRIM("Number of Certified Beds") AS DOUBLE) AS certified_beds,
                    TRY_CAST(TRIM("Average Number of Residents per Day") AS DOUBLE) AS avg_residents_per_day,
                    TRY_CAST(TRIM("Overall Rating") AS DOUBLE) AS overall_rating,
                    TRY_CAST(TRIM("Staffing Rating") AS DOUBLE) AS staffing_rating,
                    TRY_CAST(TRIM("Reported Nurse Aide Staffing Hours per Resident per Day") AS DOUBLE) AS reported_aide_hprd,
                    TRY_CAST(TRIM("Reported Total Nurse Staffing Hours per Resident per Day") AS DOUBLE) AS reported_total_nurse_hprd
                FROM read_csv('{nh_path}', header=true, all_varchar=true, ignore_errors=true)
            ),
            nh_mapped AS (
                SELECT
                    COALESCE(g.county_fips, zp.county_fips) AS county_fips,
                    n.*
                FROM nh_raw n
                LEFT JOIN geos g
                    ON n.state_abbr = g.state_abbr
                   AND REPLACE(REPLACE(n.county_key, '.', ''), ' ', '') = REPLACE(REPLACE(g.county_key, '.', ''), ' ', '')
                LEFT JOIN zcta_primary zp ON n.zip5 = zp.zip5
            )
            SELECT
                county_fips,
                SUBSTR(county_fips, 1, 2) AS state_fips,
                COUNT(DISTINCT ccn) AS nh_facility_count,
                SUM(COALESCE(certified_beds, 0)) AS nh_certified_beds,
                SUM(COALESCE(avg_residents_per_day, 0)) AS nh_avg_residents_per_day,
                CASE WHEN SUM(COALESCE(certified_beds, 0)) > 0
                     THEN SUM(COALESCE(avg_residents_per_day, 0)) / SUM(COALESCE(certified_beds, 0)) END AS nh_occupancy_rate,
                AVG(overall_rating) AS nh_avg_overall_rating,
                AVG(staffing_rating) AS nh_avg_staffing_rating,
                AVG(reported_aide_hprd) AS nh_avg_aide_hprd,
                AVG(reported_total_nurse_hprd) AS nh_avg_total_nurse_hprd
            FROM nh_mapped
            WHERE county_fips IS NOT NULL
            GROUP BY county_fips
        ) TO '{out_nh}' (FORMAT PARQUET)
    """)
    n_nh = con.execute(f"SELECT COUNT(*), SUM(CASE WHEN state_fips='18' THEN 1 ELSE 0 END), SUM(CASE WHEN state_fips='18' THEN nh_facility_count ELSE 0 END) FROM read_parquet('{out_nh}')").fetchone()
    print(f"[ok] cms_nursing_home_county.parquet: {n_nh[0]:,} counties ({n_nh[1]} in Indiana, {int(n_nh[2])} IN facilities)")

    # 3. PBJ Daily Nurse Staffing (2026 Q2) aggregated to county
    out_pbj = (DATA_PROCESSED / "cms_pbj_county.parquet").as_posix()
    con.execute(rf"""
        COPY (
            WITH state_lookup AS (
                SELECT DISTINCT STUSAB AS state_abbr, LPAD(CAST(STATE AS VARCHAR), 2, '0') AS state_fips
                FROM read_csv('{geos_path}', delim='|', header=true, all_varchar=true, ignore_errors=true)
                WHERE SUMLEVEL = '040' AND COMPONENT = '00' AND STATE != '72'
            ),
            pbj AS (
                SELECT
                    sl.state_fips || LPAD(CAST(TRY_CAST(p.COUNTY_FIPS AS INTEGER) AS VARCHAR), 3, '0') AS county_fips,
                    sl.state_fips,
                    p.PROVNUM AS ccn,
                    TRY_CAST(p.MDScensus AS DOUBLE) AS census,
                    COALESCE(TRY_CAST(p.Hrs_CNA AS DOUBLE), 0)
                        + COALESCE(TRY_CAST(p.Hrs_NAtrn AS DOUBLE), 0)
                        + COALESCE(TRY_CAST(p.Hrs_MedAide AS DOUBLE), 0) AS aide_hrs,
                    COALESCE(TRY_CAST(p.Hrs_CNA_ctr AS DOUBLE), 0)
                        + COALESCE(TRY_CAST(p.Hrs_NAtrn_ctr AS DOUBLE), 0)
                        + COALESCE(TRY_CAST(p.Hrs_MedAide_ctr AS DOUBLE), 0) AS aide_ctr_hrs,
                    COALESCE(TRY_CAST(p.Hrs_RN AS DOUBLE), 0)
                        + COALESCE(TRY_CAST(p.Hrs_LPN AS DOUBLE), 0)
                        + COALESCE(TRY_CAST(p.Hrs_CNA AS DOUBLE), 0)
                        + COALESCE(TRY_CAST(p.Hrs_NAtrn AS DOUBLE), 0)
                        + COALESCE(TRY_CAST(p.Hrs_MedAide AS DOUBLE), 0) AS total_direct_nurse_hrs
                FROM read_csv('{pbj_path}', header=true, all_varchar=true, ignore_errors=true) p
                JOIN state_lookup sl ON TRIM(p.STATE) = sl.state_abbr
                WHERE TRY_CAST(p.MDScensus AS DOUBLE) > 0
                  AND TRY_CAST(p.COUNTY_FIPS AS INTEGER) IS NOT NULL
            )
            SELECT
                county_fips,
                state_fips,
                COUNT(DISTINCT ccn) AS pbj_facilities,
                SUM(census) AS pbj_resident_days,
                SUM(aide_hrs) / SUM(census) AS pbj_aide_hprd,
                SUM(total_direct_nurse_hrs) / SUM(census) AS pbj_total_nurse_hprd,
                CASE WHEN SUM(aide_hrs) > 0 THEN SUM(aide_ctr_hrs) / SUM(aide_hrs) END AS pbj_aide_contract_share
            FROM pbj
            GROUP BY county_fips, state_fips
        ) TO '{out_pbj}' (FORMAT PARQUET)
    """)
    n_pbj = con.execute(f"SELECT COUNT(*), SUM(CASE WHEN state_fips='18' THEN 1 ELSE 0 END) FROM read_parquet('{out_pbj}')").fetchone()
    print(f"[ok] cms_pbj_county.parquet: {n_pbj[0]:,} counties ({n_pbj[1]} in Indiana)")


if __name__ == "__main__":
    main()
