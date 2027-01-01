"""Shared utilities for the Zhengzhou housing snapshot project.

The crawlers are intentionally small, polite and resumable.  They only store
publicly visible listing fields and do not bypass login, CAPTCHA or paywalls.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "raw"
DATA = ROOT / "data"
WORK = ROOT / "work"

TZ = timezone(timedelta(hours=8))


def now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def now_slug() -> str:
    return datetime.now(TZ).strftime("%Y%m%d")


UA_DESKTOP = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
UA_MOBILE = (
    "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
)

# Zhengzhou's ten central urban / functional planning units used by the
# property portals.  The six municipal districts are joined by four
# planning/functional zones.  Counties and county-level cities are excluded
# from the "urban" default scope but can be added by extending this table.
URBAN_DISTRICTS: list[dict[str, str]] = [
    {
        "name": "金水区",
        "short": "金水",
        "ke": "jinshuiqu",
        "lianjia": "jinshuiqu",
        "fang_id": "14861",
        "anjuke": "jinshui",
    },
    {
        "name": "二七区",
        "short": "二七",
        "ke": "erqiqu",
        "lianjia": "erqiqu",
        "fang_id": "14864",
        "anjuke": "erqic",
    },
    {
        "name": "中原区",
        "short": "中原",
        "ke": "zhongyuanqu1",
        "lianjia": "zhongyuanqu1",
        "fang_id": "14862",
        "anjuke": "zhongyuanb",
    },
    {
        "name": "管城回族区",
        "short": "管城",
        "ke": "guanchenghuizuqu",
        "lianjia": "guanchenghuizuqu",
        "fang_id": "14863",
        "anjuke": "guanchenga",
    },
    {
        "name": "惠济区",
        "short": "惠济",
        "ke": "huijiqu",
        "lianjia": "huijiqu",
        "fang_id": "14865",
        "anjuke": "huiji",
    },
    {
        "name": "上街区",
        "short": "上街",
        "ke": "shangjiequ",
        "lianjia": "shangjiequ",
        "fang_id": "14872",
        "anjuke": "zzshangjiequ",
    },
    {
        "name": "郑东新区",
        "short": "郑东新区",
        "ke": "zhengdongxinqu",
        "lianjia": "zhengdongxinqu",
        "fang_id": "842",
        "anjuke": "zhengdongxinqu",
    },
    {
        "name": "高新区",
        "short": "高新",
        "ke": "zhengzhougaoxinjishuchanyekaifaqu",
        "lianjia": "zhengzhougaoxinjishuchanyekaifaqu",
        "fang_id": "14870",
        "anjuke": "gaoxinqub",
    },
    {
        "name": "经开区",
        "short": "经开",
        "ke": "zhengzhoujingjijishukaifaqu",
        "lianjia": "zhengzhoujingjijishukaifaqu",
        "fang_id": "14871",
        "anjuke": "jingkaiz",
    },
    {
        "name": "航空港区",
        "short": "航空港",
        "ke": "hangkonggangqu",
        "lianjia": "hangkonggangqu",
        "fang_id": "12100",
        "anjuke": "hangkongganga",
    },
]

ALL_DISTRICTS: list[dict[str, str]] = URBAN_DISTRICTS + [
    {"name": "中牟县", "short": "中牟", "ke": "zhongmuxian", "lianjia": "zhongmuxian", "fang_id": "14866", "anjuke": "zhongmou"},
    {"name": "新郑市", "short": "新郑", "ke": "xinzhengshi", "lianjia": "xinzhengshi", "fang_id": "14869", "anjuke": "xinzhengshi"},
    {"name": "荥阳市", "short": "荥阳", "ke": "xingyangshi", "lianjia": "xingyangshi", "fang_id": "14867", "anjuke": "zzxingyangshi"},
    {"name": "新密市", "short": "新密", "ke": "xinmishi", "lianjia": "xinmishi", "fang_id": "14868", "anjuke": "xinmishi"},
    {"name": "登封市", "short": "登封", "ke": "dengfengshi", "lianjia": "dengfengshi", "fang_id": "14823", "anjuke": "dengfengshi"},
    {"name": "巩义市", "short": "巩义", "ke": "gongyishi", "lianjia": "gongyishi", "fang_id": "14824", "anjuke": "gongyishi"},
]

DISTRICT_BY_NAME = {d["name"]: d for d in ALL_DISTRICTS}
DISTRICT_ALIASES = {
    "金水": "金水区", "金水区": "金水区", "二七": "二七区", "二七区": "二七区",
    "中原": "中原区", "中原区": "中原区", "管城": "管城回族区", "管城区": "管城回族区",
    "管城回族区": "管城回族区", "惠济": "惠济区", "惠济区": "惠济区", "上街": "上街区",
    "上街区": "上街区", "郑东新区": "郑东新区", "郑东": "郑东新区", "高新": "高新区",
    "高新区": "高新区", "经开": "经开区", "经开区": "经开区", "航空港": "航空港区",
    "航空港区": "航空港区", "中牟": "中牟县", "中牟县": "中牟县", "新郑": "新郑市",
    "新郑市": "新郑市", "荥阳": "荥阳市", "荥阳市": "荥阳市", "新密": "新密市",
    "新密市": "新密市", "登封": "登封市", "登封市": "登封市", "巩义": "巩义市", "巩义市": "巩义市",
}


def district_from_text(text: str | None) -> str | None:
    if not text:
        return None
    for alias in sorted(DISTRICT_ALIASES, key=len, reverse=True):
        if alias in text:
            return DISTRICT_ALIASES[alias]
    return None


def clean(text: Any) -> str:
    if text is None:
        return ""
    return " ".join(str(text).replace("\xa0", " ").split()).strip()


def to_float(value: Any) -> float | None:
    if value is None:
        return None
    m = re.search(r"-?[\d,]+(?:\.\d+)?", str(value))
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


def to_int(value: Any) -> int | None:
    f = to_float(value)
    return int(round(f)) if f is not None else None


XINFANG_UNIT_PRICE_RE = re.compile(
    r"([\d,]+(?:\.\d+)?)\s*元\s*/\s*(?:㎡|平(?:方米)?|m²|m2)"
)
XINFANG_TOTAL_PRICE_RE = re.compile(
    r"(?:总价\s*)?([\d,]+(?:\.\d+)?)"
    r"(?:\s*[-~—至]\s*([\d,]+(?:\.\d+)?))?"
    r"\s*[（(]?\s*(?:万元|万)\s*/\s*套"
)


def parse_xinfang_price_text(text: Any) -> tuple[float | None, float | None, float | None]:
    """Parse a new-house price text block into (unit_yuan_sqm, total_min_wan, total_max_wan).

    The unit label decides the column.  A card such as ``"42.5-93.5 (万/套)(总价)"``
    carries only a total-price range: it must never be written into the per-m² field.
    ``None`` means the source did not provide that price.
    """
    s = clean(text)
    unit = XINFANG_UNIT_PRICE_RE.search(s)
    total = XINFANG_TOTAL_PRICE_RE.search(s)
    unit_value = to_float(unit.group(1)) if unit else None
    total_min = to_float(total.group(1)) if total else None
    total_max = to_float(total.group(2)) if total and total.group(2) else None
    return unit_value, total_min, total_max


def sha1(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def normalize_name(name: str | None) -> str:
    """Normalise a community name for conservative cross-source matching."""
    s = clean(name).lower()
    s = s.replace("（", "(").replace("）", ")").replace("·", "").replace("•", "")
    s = s.replace(" ", "")
    s = re.sub(r"[()\[\]【】\-—_]", "", s)
    # Common marketing / branch suffixes are NOT stripped aggressively.
    return s


def atomic_write_text(path: Path, text: str, encoding: str = "utf-8") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding=encoding)
    tmp.replace(path)


def write_gz(path: Path, data: bytes | str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        data = data.encode("utf-8")
    tmp = path.with_suffix(path.suffix + ".tmp")
    with gzip.open(tmp, "wb", compresslevel=6) as f:
        f.write(data)
    tmp.replace(path)


def read_gz(path: Path) -> str:
    with gzip.open(path, "rt", encoding="utf-8", errors="replace") as f:
        return f.read()


def db_path(name: str) -> Path:
    WORK.joinpath("db").mkdir(parents=True, exist_ok=True)
    return WORK / "db" / f"{name}.sqlite3"


LISTING_COLUMNS = [
    "source", "source_id", "captured_at", "url", "title", "community_name",
    "community_id", "city", "district_name", "business_area", "total_price_wan",
    "unit_price_yuan_sqm", "layout", "bedrooms", "living_rooms", "area_sqm",
    "floor_desc", "total_floors", "orientation", "decoration", "building_type",
    "build_year", "follow_count", "publish_age_text", "tags_json", "image_url",
    "raw_path", "list_page", "list_sort", "extra_json", "property_type", "house_age",
]

# Reference year used for 房龄 (house age).  For new houses (xinfang) build_year
# is the delivery year when known, and house_age is 0 (a new home has no age).
# The current snapshot is verified/repaired on 2027-01-01; second-hand age is
# therefore measured as 2027 - build_year.
REFERENCE_YEAR = 2027


def compute_house_age(build_year: Any, property_type: str | None = "ershoufang") -> int | None:
    """Return 房龄 in whole years relative to REFERENCE_YEAR.

    * second-hand: REFERENCE_YEAR - build_year (clamped at 0..120); None if unknown.
    * new house: always 0 (a new-home project record represents a new home, not a resale unit).
    """
    try:
        year = int(build_year) if build_year not in (None, "") else None
    except (TypeError, ValueError):
        year = None
    if property_type == "xinfang":
        return 0
    if year is None:
        return None
    return max(0, min(120, REFERENCE_YEAR - year))


def init_db(name: str) -> sqlite3.Connection:
    path = db_path(name)
    con = sqlite3.connect(path, timeout=60)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute(
        """CREATE TABLE IF NOT EXISTS listings (
            source TEXT NOT NULL, source_id TEXT NOT NULL, captured_at TEXT,
            url TEXT, title TEXT, community_name TEXT, community_id TEXT,
            city TEXT, district_name TEXT, business_area TEXT,
            total_price_wan REAL, unit_price_yuan_sqm REAL, layout TEXT,
            bedrooms INTEGER, living_rooms INTEGER, area_sqm REAL,
            floor_desc TEXT, total_floors INTEGER, orientation TEXT,
            decoration TEXT, building_type TEXT, build_year INTEGER,
            follow_count INTEGER, publish_age_text TEXT, tags_json TEXT,
            image_url TEXT, raw_path TEXT, list_page INTEGER, list_sort TEXT,
            extra_json TEXT,
            property_type TEXT DEFAULT 'ershoufang',
            house_age INTEGER,
            PRIMARY KEY (source, source_id)
        )"""
    )
    con.execute(
        """CREATE TABLE IF NOT EXISTS crawl_log (
            source TEXT, url TEXT, path TEXT, status INTEGER, ok INTEGER,
            note TEXT, fetched_at TEXT, PRIMARY KEY (source, url, fetched_at)
        )"""
    )
    con.execute(
        """CREATE TABLE IF NOT EXISTS price_history (
            source TEXT, source_id TEXT, observed_at TEXT, total_price_wan REAL,
            unit_price_yuan_sqm REAL, kind TEXT, evidence_url TEXT, raw_path TEXT,
            PRIMARY KEY (source, source_id, observed_at, kind)
        )"""
    )
    con.execute(
        """CREATE TABLE IF NOT EXISTS fang_details (
            source_id TEXT PRIMARY KEY, url TEXT, captured_at TEXT, raw_path TEXT,
            title TEXT, community_name TEXT, district_name TEXT, business_area TEXT,
            address TEXT, total_price_wan REAL, unit_price_yuan_sqm REAL,
            layout TEXT, area_sqm REAL, floor_desc TEXT, orientation TEXT,
            decoration TEXT, publish_date TEXT, subway_text TEXT,
            bd09_lng REAL, bd09_lat REAL, wgs84_lng REAL, wgs84_lat REAL,
            coord_precision TEXT, business_avg_price REAL, business_mom_pct REAL,
            extra_json TEXT
        )"""
    )
    con.execute(
        """CREATE TABLE IF NOT EXISTS price_trends (
            source TEXT, scope TEXT, period TEXT, metric TEXT, value REAL,
            unit TEXT, yoy_pct REAL, mom_pct REAL, evidence_url TEXT, raw_path TEXT,
            captured_at TEXT, PRIMARY KEY (source, scope, period, metric)
        )"""
    )
    con.execute(
        """CREATE TABLE IF NOT EXISTS community_profiles (
            source TEXT, source_id TEXT, captured_at TEXT, raw_path TEXT,
            name TEXT, district_name TEXT, business_area TEXT, address TEXT,
            avg_price REAL, property_fee TEXT, build_year TEXT, building_count TEXT,
            household_count TEXT, property_company TEXT, developer TEXT,
            green_ratio TEXT, plot_ratio TEXT, extra_json TEXT,
            PRIMARY KEY (source, source_id)
        )"""
    )
    con.commit()
    return con


# Filter indexes for the delivered read-mostly database.  Every row of the
# 368,427 listings is covered by these indexes; SQLite can pick the relevant
# one for source/district/type/price/area/rooms/year/floor/follow/status and
# for listing_points location / bbox lookups.  Substring filters (orientation,
# decoration, building type, layout) still use LIKE by design; FTS5 trigram
# covers free-text keywords of 3+ characters.
FILTER_INDEX_STATEMENTS = [
    # Core fields used by /api/listings and /api/map/* (keep the original names).
    "CREATE INDEX IF NOT EXISTS idx_listings_district ON listings(district_name)",
    "CREATE INDEX IF NOT EXISTS idx_listings_source ON listings(source)",
    "CREATE INDEX IF NOT EXISTS idx_listings_unit_price ON listings(unit_price_yuan_sqm)",
    "CREATE INDEX IF NOT EXISTS idx_listings_property_type ON listings(property_type)",
    "CREATE INDEX IF NOT EXISTS idx_listings_build_year ON listings(build_year)",
    "CREATE INDEX IF NOT EXISTS idx_listings_house_age ON listings(house_age)",
    "CREATE INDEX IF NOT EXISTS idx_listings_area ON listings(area_sqm)",
    # Remaining filters exposed by the sidebar / API.
    "CREATE INDEX IF NOT EXISTS idx_listings_total_price ON listings(total_price_wan)",
    "CREATE INDEX IF NOT EXISTS idx_listings_follow ON listings(follow_count)",
    "CREATE INDEX IF NOT EXISTS idx_listings_total_floors ON listings(total_floors)",
    "CREATE INDEX IF NOT EXISTS idx_listings_bedrooms ON listings(bedrooms)",
    "CREATE INDEX IF NOT EXISTS idx_listings_layout ON listings(layout)",
    "CREATE INDEX IF NOT EXISTS idx_listings_status ON listings(json_extract(extra_json, '$.status'))",
    "CREATE INDEX IF NOT EXISTS idx_listings_orientation ON listings(orientation)",
    "CREATE INDEX IF NOT EXISTS idx_listings_decoration ON listings(decoration)",
    "CREATE INDEX IF NOT EXISTS idx_listings_building_type ON listings(building_type)",
    "CREATE INDEX IF NOT EXISTS idx_listings_floor_desc ON listings(floor_desc COLLATE NOCASE)",
    "CREATE INDEX IF NOT EXISTS idx_listings_business_area ON listings(business_area)",
    "CREATE INDEX IF NOT EXISTS idx_listings_community_name ON listings(community_name)",
    "CREATE INDEX IF NOT EXISTS idx_listings_captured_at ON listings(captured_at)",
    # Composite indexes for the most common combined map/street queries.
    "CREATE INDEX IF NOT EXISTS idx_listings_type_district_price ON listings(property_type, district_name, unit_price_yuan_sqm)",
    "CREATE INDEX IF NOT EXISTS idx_listings_type_source_price ON listings(property_type, source, unit_price_yuan_sqm)",
    "CREATE INDEX IF NOT EXISTS idx_listings_type_price ON listings(property_type, unit_price_yuan_sqm)",
    "CREATE INDEX IF NOT EXISTS idx_listings_source_district ON listings(source, district_name)",
    "CREATE INDEX IF NOT EXISTS idx_listings_street_group ON listings(district_name, business_area)",
    # Position table: popup location, bbox and district/community lookup.
    "CREATE INDEX IF NOT EXISTS idx_points_location ON listing_points(location_key, source, source_id)",
    "CREATE INDEX IF NOT EXISTS idx_points_lonlat ON listing_points(lon, lat)",
    "CREATE INDEX IF NOT EXISTS idx_points_district ON listing_points(district_name)",
    "CREATE INDEX IF NOT EXISTS idx_points_community ON listing_points(community_key)",
]


def ensure_filter_indexes(con: sqlite3.Connection) -> None:
    """Create all filter indexes idempotently (safe for existing databases)."""
    for ddl in FILTER_INDEX_STATEMENTS:
        con.execute(ddl)


def migrate_listings_schema(name: str) -> None:
    """Idempotently add the property_type / house_age columns to an existing source DB."""
    path = db_path(name)
    if not path.exists():
        return
    con = sqlite3.connect(path, timeout=60)
    try:
        cols = [r[1] for r in con.execute("PRAGMA table_info(listings)")]
        if not cols:
            return
        if "property_type" not in cols:
            con.execute("ALTER TABLE listings ADD COLUMN property_type TEXT DEFAULT 'ershoufang'")
        if "house_age" not in cols:
            con.execute("ALTER TABLE listings ADD COLUMN house_age INTEGER")
        con.execute("UPDATE listings SET property_type='ershoufang' WHERE property_type IS NULL OR property_type=''")
        con.execute(
            "UPDATE listings SET house_age = MAX(0, MIN(120, ? - build_year)) "
            "WHERE property_type='ershoufang' AND build_year IS NOT NULL AND house_age IS NULL",
            (REFERENCE_YEAR,),
        )
        con.execute(
            "UPDATE listings SET house_age = 0 WHERE property_type='xinfang' AND house_age IS NULL",
        )
        con.commit()
    finally:
        con.close()


def upsert_listing(con: sqlite3.Connection, record: dict[str, Any]) -> None:
    if not record.get("property_type"):
        record["property_type"] = "ershoufang"
    if record.get("house_age") is None:
        record["house_age"] = compute_house_age(record.get("build_year"), record["property_type"])
    data = {k: record.get(k) for k in LISTING_COLUMNS}
    cols = ", ".join(LISTING_COLUMNS)
    qs = ", ".join("?" for _ in LISTING_COLUMNS)
    updates = ", ".join(f"{c}=excluded.{c}" for c in LISTING_COLUMNS if c not in ("source", "source_id"))
    con.execute(
        f"INSERT INTO listings ({cols}) VALUES ({qs}) ON CONFLICT(source, source_id) DO UPDATE SET {updates}",
        [data[c] for c in LISTING_COLUMNS],
    )


def log_fetch(con: sqlite3.Connection, source: str, url: str, path: str, status: int, ok: bool, note: str = "") -> None:
    con.execute(
        "INSERT OR REPLACE INTO crawl_log(source,url,path,status,ok,note,fetched_at) VALUES (?,?,?,?,?,?,?)",
        (source, url, path, int(status), int(ok), note[:500], now_iso()),
    )
    con.commit()


def polite_sleep(seconds: float) -> None:
    if seconds > 0:
        time.sleep(seconds)
