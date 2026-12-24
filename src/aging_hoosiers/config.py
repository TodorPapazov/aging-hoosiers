from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_RAW = ROOT / "data" / "raw"
DATA_PROCESSED = ROOT / "data" / "processed"
DATA_MART = ROOT / "data" / "mart"
DATA_SAMPLE = ROOT / "data" / "sample"
SQL_DIR = ROOT / "sql"
DATA_SNAPSHOTS = ROOT / "data" / "snapshots"
DATA_INDEX = ROOT / "data" / "index"
OUTPUTS_DIR = ROOT / "outputs"
MART_DB = DATA_MART / "care_gap.duckdb"
RAG_CHUNKS_PATH = DATA_PROCESSED / "rag_chunks.parquet"
TRACES_PATH = OUTPUTS_DIR / "traces.jsonl"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

# Census Midwest Region (12 states) + Kentucky (border state)
MIDWEST_STATES = {
    "17": "IL", "18": "IN", "19": "IA", "20": "KS",
    "26": "MI", "27": "MN", "29": "MO", "31": "NE",
    "38": "ND", "39": "OH", "46": "SD", "55": "WI",
}

MIDWEST_ABBRS = set(MIDWEST_STATES.values())

STATE_FIPS_TO_ABBR = {
    "01": "AL", "02": "AK", "04": "AZ", "05": "AR", "06": "CA", "08": "CO", "09": "CT",
    "10": "DE", "11": "DC", "12": "FL", "13": "GA", "15": "HI", "16": "ID", "17": "IL",
    "18": "IN", "19": "IA", "20": "KS", "21": "KY", "22": "LA", "23": "ME", "24": "MD",
    "25": "MA", "26": "MI", "27": "MN", "28": "MS", "29": "MO", "30": "MT", "31": "NE",
    "32": "NV", "33": "NH", "34": "NJ", "35": "NM", "36": "NY", "37": "NC", "38": "ND",
    "39": "OH", "40": "OK", "41": "OR", "42": "PA", "44": "RI", "45": "SC", "46": "SD",
    "47": "TN", "48": "TX", "49": "UT", "50": "VT", "51": "VA", "53": "WA", "54": "WV",
    "55": "WI", "56": "WY",
}
