-- Staging layer: load processed Parquet files into clean DuckDB tables.

CREATE OR REPLACE TABLE stg_stats_indiana_projections AS
SELECT
    CAST(year AS INTEGER) AS year,
    county_fips,
    county_name,
    CAST(is_state AS BOOLEAN) AS is_state,
    CAST(pop_total AS BIGINT) AS pop_total,
    CAST(pop_65_69 AS BIGINT) AS pop_65_69,
    CAST(pop_70_74 AS BIGINT) AS pop_70_74,
    CAST(pop_75_79 AS BIGINT) AS pop_75_79,
    CAST(pop_80_84 AS BIGINT) AS pop_80_84,
    CAST(pop_85_plus AS BIGINT) AS pop_85_plus,
    CAST(pop_65_plus AS BIGINT) AS pop_65_plus,
    CAST(pop_80_plus AS BIGINT) AS pop_80_plus,
    CAST(share_65_plus AS DOUBLE) AS share_65_plus,
    CAST(share_80_plus AS DOUBLE) AS share_80_plus
FROM read_parquet('data/processed/stats_indiana_projections.parquet');

CREATE OR REPLACE TABLE stg_census_county_baseline AS
SELECT * FROM read_parquet('data/processed/census_county_baseline.parquet');

CREATE OR REPLACE TABLE stg_acs_county_vulnerability AS
SELECT * FROM read_parquet('data/processed/acs_county_vulnerability.parquet');

CREATE OR REPLACE TABLE stg_cms_home_health_county AS
SELECT * FROM read_parquet('data/processed/cms_home_health_county.parquet');

CREATE OR REPLACE TABLE stg_cms_nursing_home_county AS
SELECT * FROM read_parquet('data/processed/cms_nursing_home_county.parquet');

CREATE OR REPLACE TABLE stg_cms_pbj_county AS
SELECT * FROM read_parquet('data/processed/cms_pbj_county.parquet');

CREATE OR REPLACE TABLE stg_bls_aide_state AS
SELECT * FROM read_parquet('data/processed/bls_aide_state.parquet');

CREATE OR REPLACE TABLE stg_bls_aide_in_metro AS
SELECT * FROM read_parquet('data/processed/bls_aide_in_metro.parquet');

CREATE OR REPLACE TABLE stg_cooper_state_projections AS
SELECT * FROM read_parquet('data/processed/cooper_state_projections.parquet');
