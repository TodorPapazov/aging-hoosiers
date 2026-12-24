"""Ingest BLS OEWS May 2025 aide workforce (31-1120) and Weldon Cooper Center 2026 state projections."""
from __future__ import annotations
import zipfile
import openpyxl
import pandas as pd
from aging_hoosiers.config import DATA_PROCESSED, DATA_RAW


def _to_float(v):
    if v is None:
        return None
    s = str(v).strip()
    if s in ("", "*", "**", "#"):
        return None
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def ingest_bls_state() -> None:
    zpath = DATA_RAW / "oesm25st.zip"
    with zipfile.ZipFile(zpath) as zf:
        xlsx_name = next(n for n in zf.namelist() if n.endswith(".xlsx"))
        with zf.open(xlsx_name) as f:
            wb = openpyxl.load_workbook(f, read_only=True, data_only=True)
            ws = wb.active
            rows = ws.iter_rows(values_only=True)
            headers = list(next(rows))
            idx = {h: i for i, h in enumerate(headers)}
            recs = []
            for r in rows:
                if r[idx["OCC_CODE"]] != "31-1120":
                    continue
                area_type = str(r[idx["AREA_TYPE"]])
                if area_type not in ("2", "1"):  # 2=State, 1=US
                    continue
                recs.append(
                    {
                        "state_fips": str(r[idx["AREA"]]).zfill(2),
                        "state_abbr": str(r[idx["PRIM_STATE"]]).strip(),
                        "state_name": str(r[idx["AREA_TITLE"]]).strip(),
                        "aide_employment": _to_float(r[idx["TOT_EMP"]]),
                        "aide_jobs_per_1000": _to_float(r[idx["JOBS_1000"]]),
                        "aide_location_quotient": _to_float(r[idx["LOC_QUOTIENT"]]),
                        "aide_hourly_median": _to_float(r[idx["H_MEDIAN"]]),
                        "aide_annual_median": _to_float(r[idx["A_MEDIAN"]]),
                        "aide_hourly_mean": _to_float(r[idx["H_MEAN"]]),
                    }
                )
    df = pd.DataFrame(recs)
    # Also compute US totals/weighted median from state rows if US row isn't in state file
    out = DATA_PROCESSED / "bls_aide_state.parquet"
    df.to_parquet(out, index=False)
    print(f"[ok] bls_aide_state.parquet: {len(df)} rows")


def ingest_bls_indiana_metros() -> None:
    zpath = DATA_RAW / "oesm25ma.zip"
    recs = []
    with zipfile.ZipFile(zpath) as zf:
        for xlsx_name in [n for n in zf.namelist() if n.endswith(".xlsx") and "file_descriptions" not in n]:
            area_kind = "metro" if "MSA" in xlsx_name else "nonmetro"
            with zf.open(xlsx_name) as f:
                wb = openpyxl.load_workbook(f, read_only=True, data_only=True)
                ws = wb.active
                rows = ws.iter_rows(values_only=True)
                headers = list(next(rows))
                idx = {h: i for i, h in enumerate(headers)}
                for r in rows:
                    if r[idx["OCC_CODE"]] != "31-1120":
                        continue
                    prim = str(r[idx["PRIM_STATE"]]).strip()
                    title = str(r[idx["AREA_TITLE"]]).strip()
                    if prim == "IN" or ", IN" in title or "-IN" in title:
                        recs.append(
                            {
                                "area_code": str(r[idx["AREA"]]).strip(),
                                "area_title": title,
                                "area_kind": area_kind,
                                "prim_state": prim,
                                "aide_employment": _to_float(r[idx["TOT_EMP"]]),
                                "aide_jobs_per_1000": _to_float(r[idx["JOBS_1000"]]),
                                "aide_location_quotient": _to_float(r[idx["LOC_QUOTIENT"]]),
                                "aide_hourly_median": _to_float(r[idx["H_MEDIAN"]]),
                                "aide_annual_median": _to_float(r[idx["A_MEDIAN"]]),
                            }
                        )
    df = pd.DataFrame(recs).drop_duplicates("area_code")
    out = DATA_PROCESSED / "bls_aide_in_metro.parquet"
    df.to_parquet(out, index=False)
    print(f"[ok] bls_aide_in_metro.parquet: {len(df)} Indiana metro/nonmetro areas")


def ingest_cooper_projections() -> None:
    wb = openpyxl.load_workbook(DATA_RAW / "WCCPS_NPP_V2026_AGE_SEX.xlsx", read_only=True, data_only=True)
    recs = []
    for sheet_name in wb.sheetnames:
        year = int(sheet_name)
        ws = wb[sheet_name]
        ws.reset_dimensions()
        headers = None
        for row in ws.iter_rows(values_only=True):
            if row and row[0] == "FIPS":
                headers = [str(c).strip() if c is not None else "" for c in row]
                continue
            if headers is None or not row or row[0] is None:
                continue
            d = dict(zip(headers, row))
            if str(d.get("Sex", "")).strip() != "Total":
                continue
            fips = str(d["FIPS"]).strip().zfill(2)
            pop_total = _to_float(d.get("Total Population"))
            p65_69 = _to_float(d.get("65 to 69")) or 0.0
            p70_74 = _to_float(d.get("70 to 74")) or 0.0
            p75_79 = _to_float(d.get("75 to 79")) or 0.0
            p80_84 = _to_float(d.get("80 to 84")) or 0.0
            p85_p = _to_float(d.get("85+")) or 0.0
            recs.append(
                {
                    "year": year,
                    "state_fips": fips,
                    "state_name": str(d["Name"]).strip(),
                    "pop_total": pop_total,
                    "pop_65_plus": p65_69 + p70_74 + p75_79 + p80_84 + p85_p,
                    "pop_80_plus": p80_84 + p85_p,
                }
            )
    df = pd.DataFrame(recs)
    out = DATA_PROCESSED / "cooper_state_projections.parquet"
    df.to_parquet(out, index=False)
    print(f"[ok] cooper_state_projections.parquet: {len(df)} rows ({df['year'].unique().tolist()})")


def main() -> None:
    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    ingest_bls_state()
    ingest_bls_indiana_metros()
    ingest_cooper_projections()


if __name__ == "__main__":
    main()
