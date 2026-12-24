"""Reproducible downloader for verified public datasets."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import requests
from aging_hoosiers.config import DATA_RAW, USER_AGENT

STATIC_FILES: dict[str, str] = {
    "cc-est2025-agesex-all.csv": "https://www2.census.gov/programs-surveys/popest/datasets/2020-2025/counties/asrh/cc-est2025-agesex-all.csv",
    "acsdt5y2024-b09020.dat": "https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-b09020.dat",
    "acsdt5y2024-b17001.dat": "https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-b17001.dat",
    "acsdt5y2024-b19013.dat": "https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-b19013.dat",
    "Geos20245YR.txt": "https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/documentation/Geos20245YR.txt",
    "tab20_zcta520_county20_natl.txt": "https://www2.census.gov/geo/docs/maps-data/data/rel2020/zcta520/tab20_zcta520_county20_natl.txt",
    "cb_2024_us_county_5m.zip": "https://www2.census.gov/geo/tiger/GENZ2024/shp/cb_2024_us_county_5m.zip",
    "oesm25st.zip": "https://www.bls.gov/oes/special-requests/oesm25st.zip",
    "oesm25ma.zip": "https://www.bls.gov/oes/special-requests/oesm25ma.zip",
    "WCCPS_NPP_V2026_AGE_SEX.xlsx": "https://www.coopercenter.org/sites/default/files/2026-07/WCCPS_NPP_V2026_AGE_SEX.xlsx",
    "PBJ_dailynursestaffing_CY2026Q2.csv": "https://data.cms.gov/sites/default/files/2026-10/80764db3-e543-4584-8d8b-a0bba30e703b/PBJ_dailynursestaffing_CY2026Q2.csv",
}

CMS_PDC_META_URL = "https://data.cms.gov/provider-data/api/1/metastore/schemas/dataset/items?show-reference-ids=false"
CMS_PDC_IDS = {
    "6jpm-sxkc": "HH_Provider_Oct2026.csv",
    "m5eg-upu5": "HH_Zip_Oct2026.csv",
    "4pq5-n9py": "NH_ProviderInfo_Nov2026.csv",
}


def download_file(url: str, dest: Path, force: bool = False) -> None:
    if dest.exists() and dest.stat().st_size > 0 and not force:
        print(f"[skip] {dest.name} already exists ({dest.stat().st_size:,} bytes)")
        return
    headers = {"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"}
    print(f"[get]  {dest.name} <- {url}")
    with requests.get(url, headers=headers, stream=True, timeout=180) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_content(chunk_size=1024 * 256):
                if chunk:
                    f.write(chunk)
    print(f"[ok]   {dest.name} ({dest.stat().st_size:,} bytes)")


def resolve_cms_pdc_urls(force: bool = False) -> dict[str, str]:
    meta_path = DATA_RAW / "pdc_meta.json"
    download_file(CMS_PDC_META_URL, meta_path, force=force)
    items = json.loads(meta_path.read_text(encoding="utf-8"))
    resolved: dict[str, str] = {}
    for item in items:
        ident = item.get("identifier")
        if ident in CMS_PDC_IDS:
            dists = item.get("distribution") or []
            for d in dists:
                url = (d.get("data", d) if isinstance(d, dict) else {}).get("downloadURL")
                if url:
                    resolved[CMS_PDC_IDS[ident]] = url
                    break
    return resolved


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    DATA_RAW.mkdir(parents=True, exist_ok=True)
    for name, url in STATIC_FILES.items():
        download_file(url, DATA_RAW / name, force=args.force)
    cms_urls = resolve_cms_pdc_urls(force=args.force)
    for name, url in cms_urls.items():
        download_file(url, DATA_RAW / name, force=args.force)


if __name__ == "__main__":
    main()
