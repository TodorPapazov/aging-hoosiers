"""Fetch and parse STATS Indiana / IBRC county population projections (2020-2050, plus state 2055-2060)."""
from __future__ import annotations
import re
import time
import pandas as pd
import requests
from bs4 import BeautifulSoup
from aging_hoosiers.config import DATA_PROCESSED, DATA_RAW, USER_AGENT

POST_URL = "https://www.stats.indiana.edu/pop_proj/pop_proj.asp"
COUNTY_YEARS = [2020, 2025, 2030, 2035, 2040, 2045, 2050]
STATE_ONLY_YEARS = [2055, 2060]


def _norm_county_name(name: str) -> str:
    s = re.sub(r"\s+", " ", name.strip()).lower()
    s = re.sub(r"\s+county$", "", s)
    s = s.replace(".", "").replace(" ", "")
    return s


def _load_indiana_fips_map() -> dict[str, tuple[str, str]]:
    """Return {normalized_name: (county_fips, official_county_name)} from Census Vintage 2025."""
    cc = pd.read_csv(
        DATA_RAW / "cc-est2025-agesex-all.csv",
        encoding="latin-1",
        usecols=["STATE", "COUNTY", "CTYNAME", "YEAR"],
    )
    in_df = cc[(cc["STATE"] == 18) & (cc["YEAR"] == 7)].drop_duplicates("COUNTY")
    mapping: dict[str, tuple[str, str]] = {}
    for _, row in in_df.iterrows():
        fips = f"18{int(row['COUNTY']):03d}"
        cname = str(row["CTYNAME"]).strip()
        mapping[_norm_county_name(cname)] = (fips, cname)
    return mapping


def _parse_int(val: str) -> int:
    cleaned = re.sub(r"[^0-9-]", "", val.strip())
    return int(cleaned) if cleaned else 0


def fetch_year(year: int, session: requests.Session, geo: str = "S18;CL___") -> list[dict]:
    resp = session.post(
        POST_URL,
        data={
            "geotype": "a",
            "geo": geo,
            "year": str(year),
            "datacode": "t",
            "geo_label": "All IN Counties" if geo == "S18;CL___" else "Indiana",
        },
        headers={"User-Agent": USER_AGENT},
        timeout=60,
    )
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "lxml")
    tables = soup.find_all("table")
    target = None
    for tbl in tables:
        txt = tbl.get_text(" ", strip=True)
        if "80-84" in txt and "85+" in txt and ("Adams" in txt or "Indiana" in txt):
            target = tbl
            break
    if target is None:
        raise RuntimeError(f"Could not find projections table in STATS Indiana response for {year} ({geo})")

    rows = target.find_all("tr")
    header_cells = [c.get_text(" ", strip=True) for c in rows[0].find_all(["th", "td"])]
    col_idx = {h: i for i, h in enumerate(header_cells)}

    records = []
    for tr in rows[1:]:
        cells = [c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])]
        if len(cells) < 18:
            continue
        area = cells[0].strip()
        if not area or area.lower() == "area":
            continue
        is_state = area.lower().startswith("indiana")
        total = _parse_int(cells[col_idx["Total"]])
        age_65_69 = _parse_int(cells[col_idx["65-69"]])
        age_70_74 = _parse_int(cells[col_idx["70-74"]])
        age_75_79 = _parse_int(cells[col_idx["75-79"]])
        age_80_84 = _parse_int(cells[col_idx["80-84"]])
        age_85_plus = _parse_int(cells[col_idx["85+"]])
        age_65_plus = age_65_69 + age_70_74 + age_75_79 + age_80_84 + age_85_plus
        age_80_plus = age_80_84 + age_85_plus
        records.append(
            {
                "year": year,
                "area_raw": area,
                "is_state": is_state,
                "pop_total": total,
                "pop_65_69": age_65_69,
                "pop_70_74": age_70_74,
                "pop_75_79": age_75_79,
                "pop_80_84": age_80_84,
                "pop_85_plus": age_85_plus,
                "pop_65_plus": age_65_plus,
                "pop_80_plus": age_80_plus,
            }
        )
    return records


def main() -> None:
    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    fips_map = _load_indiana_fips_map()
    all_rows: list[dict] = []
    with requests.Session() as sess:
        for yr in COUNTY_YEARS:
            recs = fetch_year(yr, sess, geo="S18;CL___")
            print(f"[stats_indiana] {yr}: parsed {len(recs)} rows")
            all_rows.extend(recs)
            time.sleep(0.15)
        for yr in STATE_ONLY_YEARS:
            try:
                recs = fetch_year(yr, sess, geo="S18;C000")
                print(f"[stats_indiana] {yr} (state): parsed {len(recs)} rows")
                all_rows.extend(recs)
            except Exception as e:
                print(f"[stats_indiana] {yr} skipped: {e}")

    df = pd.DataFrame(all_rows)
    fips_list = []
    clean_names = []
    for _, row in df.iterrows():
        if row["is_state"]:
            fips_list.append("18000")
            clean_names.append("Indiana")
        else:
            key = _norm_county_name(row["area_raw"])
            if key not in fips_map:
                raise KeyError(f"Unmatched Indiana county name from STATS Indiana: {row['area_raw']!r}")
            fips, cname = fips_map[key]
            fips_list.append(fips)
            clean_names.append(cname)

    df["county_fips"] = fips_list
    df["county_name"] = clean_names
    df["share_65_plus"] = df["pop_65_plus"] / df["pop_total"]
    df["share_80_plus"] = df["pop_80_plus"] / df["pop_total"]

    out_path = DATA_PROCESSED / "stats_indiana_projections.parquet"
    df.to_parquet(out_path, index=False)
    n_counties = df[~df["is_state"]]["county_fips"].nunique()
    print(f"[ok] Saved {len(df)} rows ({n_counties} Indiana counties x {len(COUNTY_YEARS)} years + state) -> {out_path}")
    assert n_counties == 92, f"Expected 92 Indiana counties, got {n_counties}"


if __name__ == "__main__":
    main()
