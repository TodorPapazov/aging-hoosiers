-- Mart layer: Indiana county care-gap index, county projection time series, state benchmarks, and Indiana metro workforce.

-- =============================================================================
-- 1. mart_indiana_county_care_gap
-- County Care-Gap Index (0 to 100; higher = greater projected eldercare strain)
-- Formula uses percentile ranks across all 92 Indiana counties (robust to small-county outliers):
--   Pillar 1 — Demographic Demand Pressure (35%):
--     20%  pct_rank(growth_80_plus_2025_2040)       [higher growth -> higher pressure]
--     15%  pct_rank(share_80_plus_2040)             [higher 80+ share -> higher pressure]
--   Pillar 2 — Social & Economic Vulnerability (20%):
--     10%  pct_rank(pct_65_plus_living_alone)       [more seniors living alone -> higher pressure]
--     10%  pct_rank(pct_65_plus_poverty)            [higher 65+ poverty -> higher pressure]
--   Pillar 3 — Care Supply Deficit (35%):
--     12%  1 - pct_rank(hh_aide_agencies_per_1k_80p_2040) [fewer home-health aide agencies per 1k 80+ -> higher pressure]
--     13%  1 - pct_rank(nh_beds_per_1k_80p_2040)          [fewer nursing-home beds per 1k 80+ -> higher pressure]
--     10%  1 - pct_rank(COALESCE(aide_hprd, 0))           [lower PBJ aide staffing hours/resident/day -> higher pressure]
--   Pillar 4 — Affordability & Workforce Strain (10%):
--      5%  1 - pct_rank(median_household_income)          [lower income vs. $80K/yr care cost -> higher pressure]
--      5%  pct_rank(COALESCE(pbj_aide_contract_share, 0)) [higher contract-aide reliance -> higher workforce strain]
-- =============================================================================
CREATE OR REPLACE TABLE mart_indiana_county_care_gap AS
WITH ranked AS (
    SELECT
        *,
        PERCENT_RANK() OVER (ORDER BY growth_80_plus_2025_2040 ASC) AS pr_growth_80p,
        PERCENT_RANK() OVER (ORDER BY share_80_plus_2040 ASC) AS pr_share_80p,
        PERCENT_RANK() OVER (ORDER BY COALESCE(pct_65_plus_living_alone, 0) ASC) AS pr_living_alone,
        PERCENT_RANK() OVER (ORDER BY COALESCE(pct_65_plus_poverty, 0) ASC) AS pr_poverty_65p,
        1.0 - PERCENT_RANK() OVER (ORDER BY COALESCE(hh_aide_agencies_per_1k_80p_2040, 0) ASC) AS pr_hh_deficit,
        1.0 - PERCENT_RANK() OVER (ORDER BY COALESCE(nh_beds_per_1k_80p_2040, 0) ASC) AS pr_nh_bed_deficit,
        1.0 - PERCENT_RANK() OVER (ORDER BY COALESCE(aide_hprd, 0) ASC) AS pr_staffing_deficit,
        1.0 - PERCENT_RANK() OVER (ORDER BY COALESCE(median_household_income, 0) ASC) AS pr_income_strain,
        PERCENT_RANK() OVER (ORDER BY COALESCE(pbj_aide_contract_share, 0) ASC) AS pr_contract_strain
    FROM int_indiana_county_joined
),
scored AS (
    SELECT
        *,
        ROUND(100.0 * (0.20 * pr_growth_80p + 0.15 * pr_share_80p) / 0.35, 2) AS demand_pillar_score,
        ROUND(100.0 * (0.10 * pr_living_alone + 0.10 * pr_poverty_65p) / 0.20, 2) AS vulnerability_pillar_score,
        ROUND(100.0 * (0.12 * pr_hh_deficit + 0.13 * pr_nh_bed_deficit + 0.10 * pr_staffing_deficit) / 0.35, 2) AS supply_deficit_pillar_score,
        ROUND(100.0 * (0.05 * pr_income_strain + 0.05 * pr_contract_strain) / 0.10, 2) AS workforce_affordability_score,
        ROUND(
            100.0 * (
                0.20 * pr_growth_80p
                + 0.15 * pr_share_80p
                + 0.10 * pr_living_alone
                + 0.10 * pr_poverty_65p
                + 0.12 * pr_hh_deficit
                + 0.13 * pr_nh_bed_deficit
                + 0.10 * pr_staffing_deficit
                + 0.05 * pr_income_strain
                + 0.05 * pr_contract_strain
            ),
            2
        ) AS care_gap_index
    FROM ranked
)
SELECT
    ROW_NUMBER() OVER (ORDER BY care_gap_index DESC, county_name ASC) AS care_gap_rank,
    CASE
        WHEN care_gap_index >= 65 THEN 'High Risk'
        WHEN care_gap_index >= 50 THEN 'Elevated'
        WHEN care_gap_index >= 35 THEN 'Moderate'
        ELSE 'Lower Risk'
    END AS risk_tier,
    *
FROM scored
ORDER BY care_gap_rank;

-- =============================================================================
-- 2. mart_county_projections (full 2020-2050 Indiana county + state time series)
-- =============================================================================
CREATE OR REPLACE TABLE mart_county_projections AS
SELECT
    county_fips,
    county_name,
    is_state,
    year,
    pop_total,
    pop_65_plus,
    pop_80_84,
    pop_85_plus,
    pop_80_plus,
    share_65_plus,
    share_80_plus
FROM stg_stats_indiana_projections
ORDER BY is_state DESC, county_fips, year;

-- =============================================================================
-- 3. mart_state_benchmarks (Indiana vs. Midwest states vs. US)
-- =============================================================================
CREATE OR REPLACE TABLE mart_state_benchmarks AS
WITH census_st AS (
    SELECT
        state_fips,
        MAX(state_name) AS state_name,
        SUM(CASE WHEN year = 2025 THEN pop_total END) AS census_pop_total_2025,
        SUM(CASE WHEN year = 2025 THEN pop_65_plus END) AS census_pop_65_plus_2025,
        SUM(CASE WHEN year = 2025 THEN pop_80_plus END) AS census_pop_80_plus_2025
    FROM stg_census_county_baseline
    GROUP BY state_fips
),
cooper_st AS (
    SELECT
        state_fips,
        MAX(state_name) AS state_name,
        MAX(CASE WHEN year = 2020 THEN pop_total END) AS proj_pop_total_2020,
        MAX(CASE WHEN year = 2020 THEN pop_80_plus END) AS proj_pop_80_plus_2020,
        MAX(CASE WHEN year = 2030 THEN pop_80_plus END) AS proj_pop_80_plus_2030,
        MAX(CASE WHEN year = 2040 THEN pop_total END) AS proj_pop_total_2040,
        MAX(CASE WHEN year = 2040 THEN pop_65_plus END) AS proj_pop_65_plus_2040,
        MAX(CASE WHEN year = 2040 THEN pop_80_plus END) AS proj_pop_80_plus_2040
    FROM stg_cooper_state_projections
    GROUP BY state_fips
),
nh_st AS (
    SELECT
        state_fips,
        SUM(nh_facility_count) AS nh_facilities,
        SUM(nh_certified_beds) AS nh_certified_beds
    FROM stg_cms_nursing_home_county
    GROUP BY state_fips
),
pbj_st AS (
    SELECT
        state_fips,
        SUM(pbj_aide_hprd * pbj_resident_days) / NULLIF(SUM(pbj_resident_days), 0) AS pbj_aide_hprd_weighted
    FROM stg_cms_pbj_county
    GROUP BY state_fips
),
states AS (
    SELECT
        c.state_fips,
        b.state_abbr,
        c.state_name,
        CASE
            WHEN c.state_fips = '18' THEN 'Indiana'
            WHEN c.state_fips IN ('17','19','20','26','27','29','31','38','39','46','55') THEN 'Midwest'
            ELSE 'Other US'
        END AS region_group,
        cs.census_pop_total_2025,
        cs.census_pop_65_plus_2025,
        cs.census_pop_80_plus_2025,
        cs.census_pop_65_plus_2025 * 1.0 / NULLIF(cs.census_pop_total_2025, 0) AS share_65_plus_2025,
        cs.census_pop_80_plus_2025 * 1.0 / NULLIF(cs.census_pop_total_2025, 0) AS share_80_plus_2025,
        c.proj_pop_80_plus_2020,
        c.proj_pop_80_plus_2040,
        (c.proj_pop_80_plus_2040 - c.proj_pop_80_plus_2020) * 1.0 / NULLIF(c.proj_pop_80_plus_2020, 0) AS cooper_growth_80p_2020_2040,
        c.proj_pop_80_plus_2040 * 1.0 / NULLIF(c.proj_pop_total_2040, 0) AS cooper_share_80p_2040,
        b.aide_employment,
        b.aide_hourly_median,
        b.aide_location_quotient,
        b.aide_employment * 1000.0 / NULLIF(cs.census_pop_80_plus_2025, 0) AS aides_per_1k_80p_2025,
        nh.nh_facilities,
        nh.nh_certified_beds,
        nh.nh_certified_beds * 1000.0 / NULLIF(cs.census_pop_80_plus_2025, 0) AS nh_beds_per_1k_80p_2025,
        pbj.pbj_aide_hprd_weighted
    FROM cooper_st c
    LEFT JOIN census_st cs ON c.state_fips = cs.state_fips
    LEFT JOIN stg_bls_aide_state b ON c.state_fips = b.state_fips
    LEFT JOIN nh_st nh ON c.state_fips = nh.state_fips
    LEFT JOIN pbj_st pbj ON c.state_fips = pbj.state_fips
    WHERE c.state_fips != '00'
)
SELECT * FROM states
UNION ALL
SELECT
    'MW' AS state_fips,
    'MW' AS state_abbr,
    'Midwest (12 States)' AS state_name,
    'Benchmark' AS region_group,
    SUM(census_pop_total_2025),
    SUM(census_pop_65_plus_2025),
    SUM(census_pop_80_plus_2025),
    SUM(census_pop_65_plus_2025) * 1.0 / SUM(census_pop_total_2025),
    SUM(census_pop_80_plus_2025) * 1.0 / SUM(census_pop_total_2025),
    SUM(proj_pop_80_plus_2020),
    SUM(proj_pop_80_plus_2040),
    (SUM(proj_pop_80_plus_2040) - SUM(proj_pop_80_plus_2020)) * 1.0 / SUM(proj_pop_80_plus_2020),
    NULL AS cooper_share_80p_2040,
    SUM(aide_employment),
    SUM(aide_hourly_median * aide_employment) / NULLIF(SUM(aide_employment), 0),
    AVG(aide_location_quotient),
    SUM(aide_employment) * 1000.0 / SUM(census_pop_80_plus_2025),
    SUM(nh_facilities),
    SUM(nh_certified_beds),
    SUM(nh_certified_beds) * 1000.0 / SUM(census_pop_80_plus_2025),
    AVG(pbj_aide_hprd_weighted)
FROM states
WHERE region_group IN ('Indiana', 'Midwest')
UNION ALL
SELECT
    '00' AS state_fips,
    'US' AS state_abbr,
    'United States' AS state_name,
    'Benchmark' AS region_group,
    SUM(census_pop_total_2025),
    SUM(census_pop_65_plus_2025),
    SUM(census_pop_80_plus_2025),
    SUM(census_pop_65_plus_2025) * 1.0 / SUM(census_pop_total_2025),
    SUM(census_pop_80_plus_2025) * 1.0 / SUM(census_pop_total_2025),
    SUM(proj_pop_80_plus_2020),
    SUM(proj_pop_80_plus_2040),
    (SUM(proj_pop_80_plus_2040) - SUM(proj_pop_80_plus_2020)) * 1.0 / SUM(proj_pop_80_plus_2020),
    NULL AS cooper_share_80p_2040,
    SUM(aide_employment),
    SUM(aide_hourly_median * aide_employment) / NULLIF(SUM(aide_employment), 0),
    1.0,
    SUM(aide_employment) * 1000.0 / SUM(census_pop_80_plus_2025),
    SUM(nh_facilities),
    SUM(nh_certified_beds),
    SUM(nh_certified_beds) * 1000.0 / SUM(census_pop_80_plus_2025),
    AVG(pbj_aide_hprd_weighted)
FROM states;

-- =============================================================================
-- 4. mart_indiana_metro_workforce (BLS OEWS May 2025 Occupation 31-1120)
-- =============================================================================
CREATE OR REPLACE TABLE mart_indiana_metro_workforce AS
SELECT
    area_code,
    area_title,
    area_kind,
    prim_state,
    aide_employment,
    aide_jobs_per_1000,
    aide_location_quotient,
    aide_hourly_median,
    aide_annual_median
FROM stg_bls_aide_in_metro
ORDER BY aide_employment DESC NULLS LAST;
