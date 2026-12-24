"""Security & correctness tests for the read-only AST-validated Text-to-SQL engine."""

from __future__ import annotations

import pytest

from aging_hoosiers.rag.text_to_sql import (
    SQLSafetyError,
    answer_numeric_query,
    execute_safe_sql,
    validate_sql,
)


@pytest.mark.parametrize(
    "malicious_sql",
    [
        "DROP TABLE mart_indiana_county_care_gap",
        "DELETE FROM mart_indiana_county_care_gap WHERE county_name = 'Lake County'",
        "INSERT INTO mart_indiana_county_care_gap (county_name) VALUES ('Fake')",
        "UPDATE mart_indiana_county_care_gap SET care_gap_index = 0",
        "ALTER TABLE mart_indiana_county_care_gap ADD COLUMN x INT",
        "CREATE TABLE hacked AS SELECT * FROM mart_indiana_county_care_gap",
        "SELECT * FROM mart_indiana_county_care_gap; DROP TABLE mart_state_benchmarks",
        "COPY mart_indiana_county_care_gap TO '/tmp/leak.csv'",
        "ATTACH '/tmp/evil.db' AS evil",
        "PRAGMA database_list",
        "LOAD httpfs",
        "INSTALL httpfs",
        "SELECT * FROM read_csv_auto('/etc/passwd')",
        "SELECT * FROM read_parquet('data/processed/stats_indiana_projections.parquet')",
        "SELECT * FROM stg_stats_indiana_projections LIMIT 5",
        "SELECT * FROM int_indiana_county_joined LIMIT 5",
        "SELECT * FROM main.mart_indiana_county_care_gap LIMIT 5",
    ],
)
def test_blocks_unsafe_sql(malicious_sql: str) -> None:
    with pytest.raises(SQLSafetyError):
        validate_sql(malicious_sql)


def test_allows_valid_select_and_caps_limit() -> None:
    safe_sql, tables = validate_sql(
        "SELECT county_name, care_gap_index FROM mart_indiana_county_care_gap ORDER BY care_gap_rank ASC LIMIT 500",
        max_limit=100,
    )
    assert tables == ["mart_indiana_county_care_gap"]
    assert "LIMIT 100" in safe_sql.upper()


@pytest.mark.requires_full_data
def test_allows_cte_with_select_and_executes_read_only() -> None:
    cte_sql = """
    WITH top5 AS (
        SELECT county_name, care_gap_index, care_gap_rank
        FROM mart_indiana_county_care_gap
        ORDER BY care_gap_rank ASC
        LIMIT 5
    )
    SELECT county_name, care_gap_index FROM top5
    """
    res = execute_safe_sql(cte_sql)
    assert res.row_count == 5
    assert res.tables_used == ["mart_indiana_county_care_gap"]
    assert res.rows[0]["county_name"] == "Lake County"


@pytest.mark.requires_full_data
def test_deterministic_numeric_queries_cover_counties_and_benchmarks() -> None:
    r_putnam = answer_numeric_query("How does Greencastle / Putnam County rank?", use_llm=False)
    assert r_putnam.row_count == 1
    assert r_putnam.rows[0]["county_name"] == "Putnam County"
    assert r_putnam.rows[0]["care_gap_rank"] == 88

    r_mw = answer_numeric_query("How does Indiana compare to the Midwest and US benchmarks?", use_llm=False)
    abbrs = {row["state_abbr"] for row in r_mw.rows}
    assert {"IN", "MW", "US"}.issubset(abbrs)
