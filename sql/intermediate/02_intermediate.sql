-- Intermediate layer: pivot Indiana county projections and join supply + vulnerability.

CREATE OR REPLACE TABLE int_indiana_county_demand AS
WITH by_yr AS (
    SELECT
        county_fips,
        county_name,
        MAX(CASE WHEN year = 2020 THEN pop_total END) AS pop_total_2020,
        MAX(CASE WHEN year = 2020 THEN pop_65_plus END) AS pop_65_plus_2020,
        MAX(CASE WHEN year = 2020 THEN pop_80_plus END) AS pop_80_plus_2020,
        MAX(CASE WHEN year = 2025 THEN pop_total END) AS pop_total_2025,
        MAX(CASE WHEN year = 2025 THEN pop_65_plus END) AS pop_65_plus_2025,
        MAX(CASE WHEN year = 2025 THEN pop_80_plus END) AS pop_80_plus_2025,
        MAX(CASE WHEN year = 2030 THEN pop_total END) AS pop_total_2030,
        MAX(CASE WHEN year = 2030 THEN pop_65_plus END) AS pop_65_plus_2030,
        MAX(CASE WHEN year = 2030 THEN pop_80_plus END) AS pop_80_plus_2030,
        MAX(CASE WHEN year = 2040 THEN pop_total END) AS pop_total_2040,
        MAX(CASE WHEN year = 2040 THEN pop_65_plus END) AS pop_65_plus_2040,
        MAX(CASE WHEN year = 2040 THEN pop_80_plus END) AS pop_80_plus_2040,
        MAX(CASE WHEN year = 2050 THEN pop_total END) AS pop_total_2050,
        MAX(CASE WHEN year = 2050 THEN pop_80_plus END) AS pop_80_plus_2050
    FROM stg_stats_indiana_projections
    WHERE NOT is_state
    GROUP BY county_fips, county_name
)
SELECT
    *,
    pop_65_plus_2025 * 1.0 / NULLIF(pop_total_2025, 0) AS share_65_plus_2025,
    pop_80_plus_2025 * 1.0 / NULLIF(pop_total_2025, 0) AS share_80_plus_2025,
    pop_65_plus_2040 * 1.0 / NULLIF(pop_total_2040, 0) AS share_65_plus_2040,
    pop_80_plus_2040 * 1.0 / NULLIF(pop_total_2040, 0) AS share_80_plus_2040,
    (pop_80_plus_2040 - pop_80_plus_2020) * 1.0 / NULLIF(pop_80_plus_2020, 0) AS growth_80_plus_2020_2040,
    (pop_80_plus_2040 - pop_80_plus_2025) * 1.0 / NULLIF(pop_80_plus_2025, 0) AS growth_80_plus_2025_2040,
    (pop_80_plus_2040 - pop_80_plus_2025) AS net_add_80_plus_2025_2040
FROM by_yr;

CREATE OR REPLACE TABLE int_indiana_county_joined AS
SELECT
    d.*,
    cb.pop_total AS census_pop_total_2025,
    cb.pop_65_plus AS census_pop_65_plus_2025,
    cb.pop_80_plus AS census_pop_80_plus_2025,
    cb.median_age AS census_median_age_2025,
    a.pct_65_plus_living_alone,
    a.pop_65_plus_living_alone,
    a.pct_65_plus_poverty,
    a.pop_65_plus_below_poverty,
    a.median_household_income,
    COALESCE(hh.hh_agencies_serving, 0) AS hh_agencies_serving,
    COALESCE(hh.hh_agencies_with_aide, 0) AS hh_agencies_with_aide,
    hh.hh_avg_star_rating,
    COALESCE(hh.hh_high_rated_agencies, 0) AS hh_high_rated_agencies,
    COALESCE(nh.nh_facility_count, 0) AS nh_facility_count,
    COALESCE(nh.nh_certified_beds, 0) AS nh_certified_beds,
    COALESCE(nh.nh_avg_residents_per_day, 0) AS nh_avg_residents_per_day,
    nh.nh_occupancy_rate,
    nh.nh_avg_overall_rating,
    nh.nh_avg_staffing_rating,
    COALESCE(pbj.pbj_aide_hprd, nh.nh_avg_aide_hprd) AS aide_hprd,
    pbj.pbj_total_nurse_hprd,
    pbj.pbj_aide_contract_share,
    -- Supply per 1,000 residents aged 80+ (current 2025 and projected 2040)
    COALESCE(hh.hh_agencies_with_aide, 0) * 1000.0 / NULLIF(d.pop_80_plus_2025, 0) AS hh_aide_agencies_per_1k_80p_2025,
    COALESCE(hh.hh_agencies_with_aide, 0) * 1000.0 / NULLIF(d.pop_80_plus_2040, 0) AS hh_aide_agencies_per_1k_80p_2040,
    COALESCE(nh.nh_certified_beds, 0) * 1000.0 / NULLIF(d.pop_80_plus_2025, 0) AS nh_beds_per_1k_80p_2025,
    COALESCE(nh.nh_certified_beds, 0) * 1000.0 / NULLIF(d.pop_80_plus_2040, 0) AS nh_beds_per_1k_80p_2040
FROM int_indiana_county_demand d
LEFT JOIN stg_census_county_baseline cb
    ON d.county_fips = cb.county_fips AND cb.year = 2025
LEFT JOIN stg_acs_county_vulnerability a
    ON d.county_fips = a.county_fips
LEFT JOIN stg_cms_home_health_county hh
    ON d.county_fips = hh.county_fips
LEFT JOIN stg_cms_nursing_home_county nh
    ON d.county_fips = nh.county_fips
LEFT JOIN stg_cms_pbj_county pbj
    ON d.county_fips = pbj.county_fips;
