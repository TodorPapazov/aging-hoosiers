"""Execute SQL staging, intermediate, and mart scripts to build data/mart/care_gap.duckdb."""
from __future__ import annotations
import os
import duckdb
from aging_hoosiers.config import DATA_MART, DATA_SAMPLE, MART_DB, ROOT, SQL_DIR

SQL_FILES = [
    SQL_DIR / "staging" / "01_staging.sql",
    SQL_DIR / "intermediate" / "02_intermediate.sql",
    SQL_DIR / "mart" / "03_marts.sql",
]


def main() -> None:
    DATA_MART.mkdir(parents=True, exist_ok=True)
    DATA_SAMPLE.mkdir(parents=True, exist_ok=True)
    prev_cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        con = duckdb.connect(str(MART_DB))
        for sql_path in SQL_FILES:
            print(f"[sql] Running {sql_path.relative_to(ROOT)}")
            con.execute(sql_path.read_text(encoding="utf-8"))

        # Export small CSV sample for Git tracking / quick inspection
        con.execute(f"""
            COPY (SELECT * FROM mart_indiana_county_care_gap)
            TO '{(DATA_SAMPLE / "indiana_county_care_gap.csv").as_posix()}' (HEADER, DELIMITER ',')
        """)
        con.execute(f"""
            COPY (SELECT * FROM mart_state_benchmarks WHERE region_group IN ('Indiana', 'Midwest', 'Benchmark'))
            TO '{(DATA_SAMPLE / "midwest_us_benchmarks.csv").as_posix()}' (HEADER, DELIMITER ',')
        """)

        tables = con.execute("SHOW TABLES").fetchall()
        print(f"[ok] Built {MART_DB} with {len(tables)} tables:")
        for (t,) in tables:
            cnt = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            print(f"     - {t}: {cnt:,} rows")
        con.close()
    finally:
        os.chdir(prev_cwd)


if __name__ == "__main__":
    main()
