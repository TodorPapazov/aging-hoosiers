"""Read-only, AST-validated Text-to-SQL engine over the Aging Hoosiers DuckDB mart."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb
import sqlglot
from sqlglot import exp

from aging_hoosiers.config import MART_DB

ALLOWED_TABLES: frozenset[str] = frozenset(
    {
        "mart_indiana_county_care_gap",
        "mart_county_projections",
        "mart_state_benchmarks",
        "mart_indiana_metro_workforce",
    }
)

DISALLOWED_AST_TYPES = tuple(
    t
    for t in (
        getattr(exp, "Insert", None),
        getattr(exp, "Update", None),
        getattr(exp, "Delete", None),
        getattr(exp, "Drop", None),
        getattr(exp, "Alter", None),
        getattr(exp, "Create", None),
        getattr(exp, "Copy", None),
        getattr(exp, "Command", None),
        getattr(exp, "Pragma", None),
        getattr(exp, "Attach", None),
        getattr(exp, "Detach", None),
        getattr(exp, "Transaction", None),
        getattr(exp, "LoadData", None),
        getattr(exp, "Set", None),
        getattr(exp, "Grant", None),
        getattr(exp, "Revoke", None),
        getattr(exp, "Merge", None),
        getattr(exp, "TruncateTable", None),
    )
    if t is not None
)

FORBIDDEN_PATTERNS = re.compile(
    r"\b("
    r"insert|update|delete|drop|alter|create|replace|truncate|merge|"
    r"copy|attach|detach|pragma|export|import|call|load|install|"
    r"read_csv|read_csv_auto|read_parquet|read_json|read_json_auto|read_text|read_blob|"
    r"httpfs|glob|duckdb_secrets|duckdb_settings|current_setting|pg_sleep|system"
    r")\b",
    re.IGNORECASE,
)

SCHEMA_DESCRIPTION = """
Available read-only DuckDB mart tables (ONLY these 4 tables are allowed):
1. mart_indiana_county_care_gap (92 Indiana counties):
   county_fips, county_name, care_gap_rank (1=highest risk), care_gap_index (0-100), risk_tier,
   pop_total_2025, pop_65_plus_2025, pop_80_plus_2025, pop_80_plus_2040,
   growth_80_plus_2025_2040 (decimal, e.g. 0.648 = +64.8%), share_80_plus_2025, share_80_plus_2040,
   pct_65_plus_living_alone, pct_65_plus_poverty, median_household_income,
   hh_agencies_serving, hh_agencies_with_aide, hh_agencies_per_1k_80p_2040,
   nh_facility_count, nh_certified_beds, nh_beds_per_1k_80p_2040, aide_hprd, nurse_hprd
2. mart_county_projections (651 rows: 92 Indiana counties + Indiana state, years 2020..2050 every 5 years):
   county_fips, county_name, is_state (boolean), year, pop_total, pop_65_plus, pop_80_plus, share_65_plus, share_80_plus
3. mart_state_benchmarks (53 rows: 50 states + DC + 'MW' Midwest + 'US' United States):
   state_abbr, state_name, share_65_plus_2025, share_80_plus_2025, cooper_growth_80p_2020_2040,
   aide_employment, aide_hourly_median, aides_per_1k_80p_2025, nh_beds_per_1k_80p_2025, pbj_aide_hprd_weighted
4. mart_indiana_metro_workforce (18 Indiana metro & nonmetro areas, BLS OEWS May 2025 Occupation 31-1120):
   area_title, area_kind, aide_employment, aide_jobs_per_1000, aide_location_quotient, aide_hourly_median, aide_annual_median
""".strip()


class SQLSafetyError(ValueError):
    """Raised when a SQL statement fails read-only safety or table allowlist validation."""


@dataclass
class SqlExecutionResult:
    sql: str
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    tables_used: list[str]
    provider: str = "deterministic"
    prompt_tokens: int = 0
    completion_tokens: int = 0
    estimated_cost_usd: float = 0.0


def validate_sql(sql: str, max_limit: int = 100) -> tuple[str, list[str]]:
    """Strictly validate that SQL is a single read-only SELECT on allowlisted mart tables."""
    if not sql or not sql.strip():
        raise SQLSafetyError("Empty SQL query.")

    cleaned = sql.strip().rstrip(";").strip()
    if ";" in cleaned:
        raise SQLSafetyError("Multiple SQL statements are not allowed.")

    if FORBIDDEN_PATTERNS.search(cleaned):
        match = FORBIDDEN_PATTERNS.search(cleaned)
        raise SQLSafetyError(f"Disallowed SQL keyword or function detected: '{match.group(0)}'.")

    try:
        statements = sqlglot.parse(cleaned, read="duckdb")
    except Exception as exc:
        raise SQLSafetyError(f"SQL parse error: {exc}") from exc

    if len(statements) != 1 or statements[0] is None:
        raise SQLSafetyError("Exactly one SQL SELECT statement is required.")

    stmt = statements[0]
    if not isinstance(stmt, (exp.Select, exp.Union)):
        raise SQLSafetyError(f"Only SELECT queries are allowed (got {type(stmt).__name__}).")

    # Walk AST to block any write/DDL/command nodes
    for node in stmt.walk():
        if isinstance(node, DISALLOWED_AST_TYPES):
            raise SQLSafetyError(f"Disallowed SQL operation: {type(node).__name__}.")

    # Collect CTE names so they are not confused with physical tables
    cte_names = {
        cte.alias_or_name.lower()
        for cte in stmt.find_all(exp.CTE)
        if cte.alias_or_name
    }

    referenced_tables: set[str] = set()
    for tbl in stmt.find_all(exp.Table):
        name = (tbl.name or "").lower()
        if not name or name in cte_names:
            continue
        if tbl.db or tbl.catalog:
            raise SQLSafetyError(f"Cross-database or schema-qualified table access is disallowed: '{tbl.sql()}'.")
        if name not in ALLOWED_TABLES:
            raise SQLSafetyError(
                f"Table '{name}' is not in the allowlisted mart tables: {sorted(ALLOWED_TABLES)}."
            )
        referenced_tables.add(name)

    if not referenced_tables:
        raise SQLSafetyError("Query must reference at least one allowlisted mart table.")

    # Enforce LIMIT cap
    limit_expr = stmt.args.get("limit")
    if limit_expr is None:
        stmt = stmt.limit(max_limit)
    else:
        try:
            lim_val = int(limit_expr.expression.name)
            if lim_val > max_limit or lim_val <= 0:
                stmt.set("limit", exp.Limit(expression=exp.Literal.number(max_limit)))
        except Exception:
            stmt.set("limit", exp.Limit(expression=exp.Literal.number(max_limit)))

    safe_sql = stmt.sql(dialect="duckdb")
    return safe_sql, sorted(referenced_tables)


def execute_safe_sql(
    sql: str,
    db_path: Path = MART_DB,
    max_limit: int = 100,
    provider: str = "deterministic",
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    estimated_cost_usd: float = 0.0,
) -> SqlExecutionResult:
    safe_sql, tables_used = validate_sql(sql, max_limit=max_limit)
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rel = con.execute(safe_sql)
        cols = [d[0] for d in rel.description]
        raw_rows = rel.fetchmany(max_limit)
        rows = [dict(zip(cols, r)) for r in raw_rows]
    finally:
        con.close()

    return SqlExecutionResult(
        sql=safe_sql,
        columns=cols,
        rows=rows,
        row_count=len(rows),
        tables_used=tables_used,
        provider=provider,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        estimated_cost_usd=estimated_cost_usd,
    )


def _load_indiana_county_names(db_path: Path = MART_DB) -> list[str]:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute("SELECT county_name FROM mart_indiana_county_care_gap ORDER BY LENGTH(county_name) DESC").fetchall()
        return [r[0] for r in rows]
    finally:
        con.close()


def extract_mentioned_counties(question: str, db_path: Path = MART_DB) -> list[str]:
    q_low = question.lower()
    matched: list[str] = []
    # Notable city-to-county aliases for Indiana
    city_aliases = {
        "greencastle": "Putnam County",
        "indianapolis": "Marion County",
        "gary": "Lake County",
        "fort wayne": "Allen County",
        "evansville": "Vanderburgh County",
        "south bend": "St. Joseph County",
        "bloomington": "Monroe County",
        "carmel": "Hamilton County",
        "fishers": "Hamilton County",
        "lafayette": "Tippecanoe County",
        "terre haute": "Vigo County",
        "muncie": "Delaware County",
    }
    for city, county in city_aliases.items():
        if re.search(rf"\b{re.escape(city)}\b", q_low) and county not in matched:
            matched.append(county)

    for full_name in _load_indiana_county_names(db_path):
        short = full_name.replace(" County", "").lower()
        if re.search(rf"\b{re.escape(short)}(?:\s+county)?\b", q_low) and full_name not in matched:
            matched.append(full_name)

    return matched


def _deterministic_sql(question: str, db_path: Path = MART_DB) -> str:
    q = question.lower()
    counties = extract_mentioned_counties(question, db_path)

    # 1. Zero nursing homes / nursing home deserts
    if any(k in q for k in ("zero nursing home", "no nursing home", "0 nursing home", "nursing home desert", "without a nursing home")):
        return (
            "SELECT care_gap_rank, county_name, care_gap_index, risk_tier, "
            "pop_80_plus_2025, pop_80_plus_2040, ROUND(growth_80_plus_2025_2040 * 100, 1) AS growth_80_pct, "
            "nh_facility_count, hh_agencies_with_aide, ROUND(pct_65_plus_living_alone * 100, 1) AS alone_pct "
            "FROM mart_indiana_county_care_gap "
            "WHERE nh_facility_count = 0 "
            "ORDER BY care_gap_rank ASC LIMIT 20"
        )

    # 2. Specific county or county comparison
    if counties:
        if any(k in q for k in ("trajectory", "2020", "2030", "2050", "over time", "by year")):
            in_list = ", ".join("'" + c.replace("'", "''") + "'" for c in counties)
            return (
                "SELECT county_name, year, pop_total, pop_65_plus, pop_80_plus, "
                "ROUND(share_65_plus * 100, 1) AS pct_65_plus, ROUND(share_80_plus * 100, 1) AS pct_80_plus "
                f"FROM mart_county_projections WHERE county_name IN ({in_list}) "
                "ORDER BY county_name, year LIMIT 50"
            )
        in_list = ", ".join("'" + c.replace("'", "''") + "'" for c in counties)
        return (
            "SELECT care_gap_rank, county_name, risk_tier, care_gap_index, "
            "pop_80_plus_2025, pop_80_plus_2040, "
            "ROUND(growth_80_plus_2025_2040 * 100, 1) AS growth_80_pct, "
            "ROUND(share_80_plus_2040 * 100, 1) AS share_80_2040_pct, "
            "ROUND(pct_65_plus_living_alone * 100, 1) AS alone_65p_pct, "
            "ROUND(pct_65_plus_poverty * 100, 1) AS poverty_65p_pct, "
            "hh_agencies_with_aide, nh_facility_count, "
            "ROUND(nh_beds_per_1k_80p_2040, 1) AS nh_beds_per_1k_80p_2040, "
            "ROUND(aide_hprd, 2) AS aide_hprd, median_household_income "
            f"FROM mart_indiana_county_care_gap WHERE county_name IN ({in_list}) "
            "ORDER BY care_gap_rank ASC LIMIT 20"
        )

    # 3. Metro workforce wages/employment
    if any(k in q for k in ("metro", "msa", "nonmetro", "wage", "hourly pay", "aide pay", "salary")) and "midwest" not in q and "benchmark" not in q:
        return (
            "SELECT area_title, aide_employment, ROUND(aide_hourly_median, 2) AS aide_hourly_median, "
            "ROUND(aide_annual_median, 0) AS aide_annual_median, ROUND(aide_location_quotient, 2) AS aide_location_quotient "
            "FROM mart_indiana_metro_workforce "
            "ORDER BY aide_hourly_median DESC LIMIT 20"
        )

    # 4. State / Midwest / US benchmarks
    if any(k in q for k in ("midwest", "benchmark", "united states", "u.s.", "national", "other states", "illinois", "ohio", "michigan", "wisconsin", "kentucky")):
        return (
            "SELECT state_abbr, state_name, "
            "ROUND(share_80_plus_2025 * 100, 1) AS pct_80p_2025, "
            "ROUND(cooper_growth_80p_2020_2040 * 100, 1) AS cooper_80p_growth_pct, "
            "CAST(aide_employment AS BIGINT) AS aide_employment, "
            "ROUND(aide_hourly_median, 2) AS aide_hourly_median, "
            "ROUND(aides_per_1k_80p_2025, 1) AS aides_per_1k_80p, "
            "ROUND(nh_beds_per_1k_80p_2025, 1) AS nh_beds_per_1k_80p, "
            "ROUND(pbj_aide_hprd_weighted, 2) AS pbj_aide_hprd "
            "FROM mart_state_benchmarks "
            "WHERE state_abbr IN ('IN', 'MW', 'US', 'IL', 'OH', 'MI', 'WI', 'KY') "
            "ORDER BY CASE state_abbr WHEN 'IN' THEN 1 WHEN 'MW' THEN 2 WHEN 'US' THEN 3 ELSE 4 END, state_abbr "
            "LIMIT 15"
        )

    # 5. Statewide 80+ projection curve
    if any(k in q for k in ("statewide", "indiana's 80+", "indiana 80+", "total indiana", "all of indiana")) and any(k in q for k in ("project", "growth", "2040", "2050", "2020")):
        return (
            "SELECT year, pop_total, pop_65_plus, pop_80_plus, "
            "ROUND(share_65_plus * 100, 1) AS pct_65_plus, ROUND(share_80_plus * 100, 1) AS pct_80_plus "
            "FROM mart_county_projections WHERE is_state ORDER BY year ASC LIMIT 10"
        )

    # 6. Fastest growing 80+ counties
    if any(k in q for k in ("fastest", "highest growth", "most growth", "growing")):
        n_match = re.search(r"\btop\s+(\d+)\b", q)
        lim = min(int(n_match.group(1)), 25) if n_match else 10
        return (
            "SELECT care_gap_rank, county_name, care_gap_index, pop_80_plus_2025, pop_80_plus_2040, "
            "ROUND(growth_80_plus_2025_2040 * 100, 1) AS growth_80_pct, "
            "ROUND(share_80_plus_2040 * 100, 1) AS share_80_2040_pct "
            "FROM mart_indiana_county_care_gap "
            f"ORDER BY growth_80_plus_2025_2040 DESC LIMIT {lim}"
        )

    # 7. Lowest risk / best positioned counties
    if any(k in q for k in ("lowest risk", "lowest care-gap", "lowest care gap", "best positioned", "bottom")):
        return (
            "SELECT care_gap_rank, county_name, risk_tier, care_gap_index, pop_80_plus_2040, "
            "ROUND(growth_80_plus_2025_2040 * 100, 1) AS growth_80_pct, "
            "nh_facility_count, ROUND(nh_beds_per_1k_80p_2040, 1) AS nh_beds_per_1k_80p_2040 "
            "FROM mart_indiana_county_care_gap ORDER BY care_gap_rank DESC LIMIT 10"
        )

    # 8. Default: Top N highest care-gap counties
    n_match = re.search(r"\btop\s+(\d+)\b", q)
    lim = min(int(n_match.group(1)), 25) if n_match else 10
    return (
        "SELECT care_gap_rank, county_name, risk_tier, care_gap_index, "
        "pop_80_plus_2025, pop_80_plus_2040, "
        "ROUND(growth_80_plus_2025_2040 * 100, 1) AS growth_80_pct, "
        "nh_facility_count, ROUND(nh_beds_per_1k_80p_2040, 1) AS nh_beds_per_1k_80p_2040, "
        "ROUND(aide_hprd, 2) AS aide_hprd "
        f"FROM mart_indiana_county_care_gap ORDER BY care_gap_rank ASC LIMIT {lim}"
    )


def _llm_generate_sql(question: str) -> tuple[str, str, int, int, float] | None:
    """Optionally generate SQL via OpenAI-compatible or xAI Grok API if key is set in env."""
    xai_key = os.getenv("XAI_API_KEY")
    openai_key = os.getenv("OPENAI_API_KEY")
    if not xai_key and not openai_key:
        return None

    from openai import OpenAI

    if xai_key:
        client = OpenAI(api_key=xai_key, base_url="https://api.x.ai/v1")
        model = os.getenv("XAI_MODEL", "grok-3-mini")
        provider = f"xai:{model}"
        in_rate, out_rate = 0.30 / 1_000_000, 0.50 / 1_000_000
    else:
        client = OpenAI(api_key=openai_key)
        model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        provider = f"openai:{model}"
        in_rate, out_rate = 0.15 / 1_000_000, 0.60 / 1_000_000

    resp = client.chat.completions.create(
        model=model,
        temperature=0.0,
        messages=[
            {
                "role": "system",
                "content": (
                    "You write a single read-only DuckDB SQL SELECT query against the Aging Hoosiers mart. "
                    "Return ONLY raw SQL with no markdown fences or explanation.\n\n" + SCHEMA_DESCRIPTION
                ),
            },
            {"role": "user", "content": question},
        ],
    )
    raw_sql = (resp.choices[0].message.content or "").strip()
    raw_sql = re.sub(r"^\x60{3}(?:sql)?\s*|\s*\x60{3}$", "", raw_sql, flags=re.IGNORECASE).strip()
    usage = resp.usage
    pt = int(usage.prompt_tokens) if usage else 0
    ct = int(usage.completion_tokens) if usage else 0
    cost = round(pt * in_rate + ct * out_rate, 6)
    return raw_sql, provider, pt, ct, cost


def answer_numeric_query(
    question: str,
    db_path: Path = MART_DB,
    use_llm: bool = True,
) -> SqlExecutionResult:
    """Generate, validate, and execute read-only SQL for a natural-language data question."""
    if use_llm:
        try:
            llm_out = _llm_generate_sql(question)
            if llm_out is not None:
                raw_sql, provider, pt, ct, cost = llm_out
                return execute_safe_sql(
                    raw_sql,
                    db_path=db_path,
                    provider=provider,
                    prompt_tokens=pt,
                    completion_tokens=ct,
                    estimated_cost_usd=cost,
                )
        except Exception:
            pass  # Fall back cleanly to deterministic planner

    sql = _deterministic_sql(question, db_path=db_path)
    return execute_safe_sql(sql, db_path=db_path, provider="deterministic")
