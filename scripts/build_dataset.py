"""Merge source SQLite databases, enrich locations, and export open data files."""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import os
import re
import shutil
import sqlite3
import statistics
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from common import (
    DATA, ROOT, URBAN_DISTRICTS, ALL_DISTRICTS, WORK, REFERENCE_YEAR, clean, migrate_listings_schema,
    now_iso, normalize_name, write_gz, ensure_filter_indexes,
)
from data_quality import (
    MIN_PLAUSIBLE_BUILD_YEAR, PRICE_BAND_LOW, PRICE_BAND_HIGH, PRICE_EXCLUDED_QUALITIES,
    apply_data_quality, price_valid_sql,
)
from build_subway_mapping import build_subway_mapping
from build_listing_shots import build_listing_shots

_X_PI = math.pi * 3000.0 / 180.0
_PI = math.pi
_A = 6378245.0
_EE = 0.00669342162296594323


def _tf_lat(x: float, y: float) -> float:
    ret = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * _PI) + 20.0 * math.sin(2.0 * x * _PI)) * 2.0 / 3.0
    ret += (20.0 * math.sin(y * _PI) + 40.0 * math.sin(y / 3.0 * _PI)) * 2.0 / 3.0
    ret += (160.0 * math.sin(y / 12.0 * _PI) + 320 * math.sin(y * _PI / 30.0)) * 2.0 / 3.0
    return ret


def _tf_lng(x: float, y: float) -> float:
    ret = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * _PI) + 20.0 * math.sin(2.0 * x * _PI)) * 2.0 / 3.0
    ret += (20.0 * math.sin(x * _PI) + 40.0 * math.sin(x / 3.0 * _PI)) * 2.0 / 3.0
    ret += (150.0 * math.sin(x / 12.0 * _PI) + 300.0 * math.sin(x / 30.0 * _PI)) * 2.0 / 3.0
    return ret


def bd09_to_wgs84(lng: float, lat: float) -> tuple[float, float]:
    """BD-09 (Baidu) → GCJ-02 → WGS-84 (same conversion as scripts/crawl_fang_details.py)."""
    x = lng - 0.0065
    y = lat - 0.006
    z = math.sqrt(x * x + y * y) - 0.00002 * math.sin(y * _X_PI)
    theta = math.atan2(y, x) - 0.000003 * math.cos(x * _X_PI)
    glng, glat = z * math.cos(theta), z * math.sin(theta)
    dlat = _tf_lat(glng - 105.0, glat - 35.0)
    dlng = _tf_lng(glng - 105.0, glat - 35.0)
    radlat = glat / 180.0 * _PI
    magic = math.sin(radlat)
    magic = 1 - _EE * magic * magic
    sqrtmagic = math.sqrt(magic)
    dlat = (dlat * 180.0) / ((_A * (1 - _EE)) / (magic * sqrtmagic) * _PI)
    dlng = (dlng * 180.0) / (_A / sqrtmagic * math.cos(radlat) * _PI)
    mglat = glat + dlat
    mglng = glng + dlng
    return glng * 2 - mglng, glat * 2 - mglat


LISTING_COLS = [
    "source", "source_id", "captured_at", "url", "title", "community_name",
    "community_id", "city", "district_name", "business_area", "total_price_wan",
    "unit_price_yuan_sqm", "layout", "bedrooms", "living_rooms", "area_sqm",
    "floor_desc", "total_floors", "orientation", "decoration", "building_type",
    "build_year", "follow_count", "publish_age_text", "tags_json", "image_url",
    "raw_path", "list_page", "list_sort", "extra_json", "property_type", "house_age",
]


def make_schema(con: sqlite3.Connection) -> None:
    con.executescript(
        """
        DROP TABLE IF EXISTS listings;
        DROP TABLE IF EXISTS crawl_log;
        DROP TABLE IF EXISTS price_history;
        DROP TABLE IF EXISTS fang_details;
        DROP TABLE IF EXISTS price_trends;
        DROP TABLE IF EXISTS community_profiles;
        DROP TABLE IF EXISTS listing_points;
        DROP TABLE IF EXISTS listing_subway;
        DROP TABLE IF EXISTS community_summary;
        DROP TABLE IF EXISTS district_summary;
        DROP TABLE IF EXISTS source_summary;
        DROP TABLE IF EXISTS listings_fts;
        CREATE TABLE listings (
          source TEXT NOT NULL, source_id TEXT NOT NULL, captured_at TEXT,
          url TEXT, title TEXT, community_name TEXT, community_id TEXT,
          city TEXT, district_name TEXT, business_area TEXT,
          total_price_wan REAL, unit_price_yuan_sqm REAL, layout TEXT,
          bedrooms INTEGER, living_rooms INTEGER, area_sqm REAL,
          floor_desc TEXT, total_floors INTEGER, orientation TEXT,
          decoration TEXT, building_type TEXT, build_year INTEGER,
          follow_count INTEGER, publish_age_text TEXT, tags_json TEXT,
          image_url TEXT, raw_path TEXT, list_page INTEGER, list_sort TEXT,
          extra_json TEXT, property_type TEXT DEFAULT 'ershoufang', house_age INTEGER,
          price_quality TEXT,
          PRIMARY KEY (source, source_id)
        );
        CREATE TABLE crawl_log (
          source TEXT, url TEXT, path TEXT, status INTEGER, ok INTEGER,
          note TEXT, fetched_at TEXT, PRIMARY KEY (source, url, fetched_at)
        );
        CREATE TABLE price_history (
          source TEXT, source_id TEXT, observed_at TEXT, total_price_wan REAL,
          unit_price_yuan_sqm REAL, kind TEXT, evidence_url TEXT, raw_path TEXT,
          PRIMARY KEY (source, source_id, observed_at, kind)
        );
        CREATE TABLE fang_details (
          source_id TEXT PRIMARY KEY, url TEXT, captured_at TEXT, raw_path TEXT,
          title TEXT, community_name TEXT, district_name TEXT, business_area TEXT,
          address TEXT, total_price_wan REAL, unit_price_yuan_sqm REAL,
          layout TEXT, area_sqm REAL, floor_desc TEXT, orientation TEXT,
          decoration TEXT, publish_date TEXT, subway_text TEXT,
          bd09_lng REAL, bd09_lat REAL, wgs84_lng REAL, wgs84_lat REAL,
          coord_precision TEXT, business_avg_price REAL, business_mom_pct REAL,
          extra_json TEXT
        );
        CREATE TABLE price_trends (
          source TEXT, scope TEXT, period TEXT, metric TEXT, value REAL,
          unit TEXT, yoy_pct REAL, mom_pct REAL, evidence_url TEXT, raw_path TEXT,
          captured_at TEXT, PRIMARY KEY (source, scope, period, metric)
        );
        CREATE TABLE community_profiles (
          source TEXT, source_id TEXT, captured_at TEXT, raw_path TEXT,
          name TEXT, district_name TEXT, business_area TEXT, address TEXT,
          avg_price REAL, property_fee TEXT, build_year TEXT, building_count TEXT,
          household_count TEXT, property_company TEXT, developer TEXT,
          green_ratio TEXT, plot_ratio TEXT, extra_json TEXT,
          PRIMARY KEY (source, source_id)
        );
        CREATE TABLE listing_points (
          source TEXT, source_id TEXT, district_name TEXT, community_name TEXT,
          lon REAL, lat REAL, coord_precision TEXT, coord_origin TEXT,
          unit_price_yuan_sqm REAL, total_price_wan REAL, community_key TEXT,
          location_key TEXT, geo_level TEXT, building_name TEXT, building_seq INTEGER,
          match_method TEXT, property_type TEXT,
          PRIMARY KEY(source, source_id)
        );
        CREATE TABLE community_summary (
          community_key TEXT PRIMARY KEY, display_name TEXT, district_name TEXT,
          listing_count INTEGER, source_count INTEGER, source_counts TEXT,
          avg_unit_price REAL, median_unit_price REAL, avg_total_wan REAL,
          median_total_wan REAL, avg_area REAL, min_area REAL, max_area REAL,
          top_layouts TEXT, top_tags TEXT, top_orientations TEXT,
          lon REAL, lat REAL, coord_precision TEXT,
          sample_source TEXT, sample_source_id TEXT
        );
        CREATE TABLE district_summary (
          district_name TEXT PRIMARY KEY, short_name TEXT, listing_count INTEGER,
          community_count INTEGER, avg_unit_price REAL, median_unit_price REAL,
          latest_reference_price REAL, reference_mom_pct REAL,
          reference_period TEXT, price_points INTEGER,
          sources_json TEXT, ershoufang_count INTEGER, xinfang_count INTEGER
        );
        CREATE TABLE source_summary (
          source TEXT PRIMARY KEY, listing_count INTEGER, community_count INTEGER,
          with_coords INTEGER, captured_at TEXT, access_status TEXT,
          ershoufang_count INTEGER, xinfang_count INTEGER
        );
        """
    )
    ensure_filter_indexes(con)


def attach_sources(con: sqlite3.Connection) -> list[str]:
    available = []
    for name in ["ke", "lianjia", "fang", "anjuke", "xinfang"]:
        migrate_listings_schema(name)
        p = WORK / "db" / f"{name}.sqlite3"
        if p.exists():
            con.execute(f"ATTACH DATABASE ? AS src_{name}", (str(p),))
            available.append(name)
    return available


def copy_sources(con: sqlite3.Connection, sources: list[str]) -> None:
    lcols = ",".join(LISTING_COLS)
    for s in sources:
        con.execute(f"INSERT OR REPLACE INTO listings ({lcols}) SELECT {lcols} FROM src_{s}.listings")
        for table in ["crawl_log", "price_history"]:
            con.execute(f"INSERT OR REPLACE INTO {table} SELECT * FROM src_{s}.{table}")
    if "fang" in sources:
        for table in ["fang_details", "price_trends", "community_profiles"]:
            con.execute(f"INSERT OR REPLACE INTO {table} SELECT * FROM src_fang.{table}")
    if "anjuke" in sources:
        con.execute("INSERT OR REPLACE INTO community_profiles SELECT * FROM src_anjuke.community_profiles")
    con.commit()


def enrich_and_house_age(con: sqlite3.Connection) -> dict:
    """Fill missing build_year / building_type and compute 房龄 for every listing.

    Sources:
      * 房天下小区档案 (`community_geo`, includes 建筑年代 / 建筑类型) matched by district + normalised name;
      * same-community peer consensus (e.g. Lianjia cards have no build year; Ke cards do) — inferred,
        flagged in extra_json.build_year_source.
    New houses (xinfang) never inherit a second-hand community's build year; their build_year is
    the delivery year (or opening year) parsed from the project detail page, and house_age = 0.

    Data-quality guards (2027-01-01):
      * Fang community profiles with a placeholder year below 1950 (in this snapshot 1905) are
        rejected instead of being copied to listings; valid same-community peer years are still
        available for inference, and their source is recorded in ``build_year_source``.
      * Source listings with an implausible build_year below 1950 (one Anjuke high-rise card says
        1915) are cleared first and then may be re-inferred from valid peers; the rejected value is
        retained as ``build_year_raw`` / ``build_year_removed_reason`` in ``extra_json``.
    """
    communities, _buildings = load_community_geo()
    xq_map: dict[tuple[str, str], dict] = {}
    xq_placeholder_keys: set[tuple[str, str]] = set()
    stats = Counter()
    for key, c in communities.items():
        if c.get("name") and c.get("district") and c.get("build_year"):
            try:
                year = int(c["build_year"])
            except (TypeError, ValueError):
                continue
            if MIN_PLAUSIBLE_BUILD_YEAR <= year <= REFERENCE_YEAR + 5:
                xq_map.setdefault((str(c["district"]), normalize_name(c["name"])), {
                    "build_year": year, "building_type": c.get("building_type")})
            elif 1900 <= year < MIN_PLAUSIBLE_BUILD_YEAR:
                xq_placeholder_keys.add((str(c["district"]), normalize_name(c["name"])))
                stats["xiaoqu_years_below_floor"] += 1
    rows = con.execute(
        "SELECT source, source_id, district_name, community_name, total_floors, build_year, building_type, "
        "extra_json, property_type FROM listings"
    ).fetchall()
    # Reject implausible source years before peer consensus is calculated.  This
    # prevents 1905/1915 from being counted as valid peer evidence and lets the
    # affected rows be re-inferred from valid same-community values.
    invalid_updates: list[tuple] = []
    for r in rows:
        if r["property_type"] == "xinfang" or r["build_year"] is None:
            continue
        try:
            year = int(r["build_year"])
        except (TypeError, ValueError):
            continue
        if year >= MIN_PLAUSIBLE_BUILD_YEAR:
            continue
        extra = _safe_json_obj(r["extra_json"])
        extra["build_year_raw"] = year
        if extra.get("build_year_source"):
            extra["build_year_raw_source"] = extra["build_year_source"]
        extra["build_year_removed_reason"] = (
            f"源站/小区档案建成年份 {year} 低于合理住宅下限 {MIN_PLAUSIBLE_BUILD_YEAR}，"
            "按未知处理，不沿用为房龄依据。"
        )
        extra["build_year_quality"] = "invalid_source_year_rejected"
        extra.pop("build_year_source", None)
        invalid_updates.append((json.dumps(extra, ensure_ascii=False), r["source"], r["source_id"]))
        stats["invalid_build_year_cleared"] += 1
    if invalid_updates:
        con.executemany(
            "UPDATE listings SET build_year=NULL, house_age=NULL, extra_json=? WHERE source=? AND source_id=?",
            invalid_updates,
        )
        con.commit()
        rows = con.execute(
            "SELECT source, source_id, district_name, community_name, total_floors, build_year, building_type, "
            "extra_json, property_type FROM listings"
        ).fetchall()
    placeholder_candidates = {
        (r["source"], r["source_id"])
        for r in rows
        if r["property_type"] != "xinfang"
        and not r["build_year"]
        and (r["district_name"] or "", normalize_name(r["community_name"] or "")) in xq_placeholder_keys
    }
    stats["xiaoqu_placeholder_rows"] = len(placeholder_candidates)
    peer_years: dict[tuple[str, str], Counter] = defaultdict(Counter)
    peer_types: dict[tuple[str, str], Counter] = defaultdict(Counter)
    for r in rows:
        key = (r["district_name"] or "", normalize_name(r["community_name"] or ""))
        if not key[1]:
            continue
        if r["build_year"]:
            peer_years[key][int(r["build_year"])] += 1
        if r["building_type"]:
            peer_types[key][str(r["building_type"])] += 1
    year_updates: list[tuple] = []
    type_updates: list[tuple] = []
    for r in rows:
        key = (r["district_name"] or "", normalize_name(r["community_name"] or ""))
        if not key[1]:
            continue
        try:
            extra = json.loads(r["extra_json"] or "{}")
            if not isinstance(extra, dict):
                extra = {}
        except Exception:
            extra = {}
        is_placeholder = (r["source"], r["source_id"]) in placeholder_candidates
        changed = False
        if not r["build_year"] and r["property_type"] != "xinfang":
            year = None
            source_note = None
            xq = xq_map.get(key)
            if xq and xq.get("build_year"):
                year = xq["build_year"]
                source_note = "房天下小区档案（按区县+小区名匹配）"
                stats["year_from_xiaoqu"] += 1
            elif peer_years.get(key):
                year, n = peer_years[key].most_common(1)[0]
                source_note = f"同小区其他来源推断（{n} 条同小区记录）"
                stats["year_from_peer"] += 1
            if year:
                extra["build_year_source"] = source_note
                if extra.get("build_year_raw") is not None:
                    extra["build_year_quality"] = "invalid_source_year_replaced_by_inference"
                year_updates.append((year, json.dumps(extra, ensure_ascii=False), r["source"], r["source_id"]))
                changed = True
                if is_placeholder:
                    stats["xiaoqu_placeholder_recovered"] += 1
            elif is_placeholder:
                stats["xiaoqu_placeholder_remaining_unknown"] += 1
        if not r["building_type"] and r["property_type"] != "xinfang":
            btype = None
            source_note = None
            xq = xq_map.get(key)
            if xq and xq.get("building_type"):
                btype = xq["building_type"]
                source_note = "房天下小区档案"
            elif peer_types.get(key):
                btype, n = peer_types[key].most_common(1)[0]
                source_note = f"同小区其他来源推断（{n} 条）"
            if btype:
                extra["building_type_source"] = source_note
                type_updates.append((btype, json.dumps(extra, ensure_ascii=False), r["source"], r["source_id"]))
                stats["type_filled"] += 1
                changed = True
        if changed and r["build_year"] and not extra.get("build_year_source"):
            # keep existing build year; nothing to update here
            pass
    if year_updates:
        con.executemany(
            "UPDATE listings SET build_year=?, extra_json=? WHERE source=? AND source_id=?", year_updates
        )
    if type_updates:
        con.executemany(
            "UPDATE listings SET building_type=?, extra_json=? WHERE source=? AND source_id=?", type_updates
        )
    con.execute(
        "UPDATE listings SET house_age = MAX(0, MIN(120, ? - build_year)) WHERE property_type='ershoufang' AND build_year IS NOT NULL",
        (REFERENCE_YEAR,),
    )
    con.execute(
        "UPDATE listings SET house_age = 0 WHERE property_type='xinfang'",
    )
    stats["reference_year"] = REFERENCE_YEAR
    stats["build_year_min_plausible"] = MIN_PLAUSIBLE_BUILD_YEAR
    con.commit()
    stats["build_year_total"] = con.execute("SELECT COUNT(*) FROM listings WHERE build_year IS NOT NULL").fetchone()[0]
    stats["house_age_total"] = con.execute("SELECT COUNT(*) FROM listings WHERE house_age IS NOT NULL").fetchone()[0]
    return dict(stats)


def build_gazetteer(con: sqlite3.Connection) -> tuple[dict[tuple[str, str], dict], dict[str, list[dict]]]:
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in con.execute(
        "SELECT community_name,district_name,wgs84_lng,wgs84_lat FROM fang_details WHERE wgs84_lng IS NOT NULL AND wgs84_lat IS NOT NULL AND community_name IS NOT NULL AND district_name IS NOT NULL"
    ):
        key = normalize_name(r["community_name"])
        if len(key) < 2:
            continue
        groups[(key, r["district_name"])].append({"lon": r["wgs84_lng"], "lat": r["wgs84_lat"]})
    by_key: dict[tuple[str, str], dict] = {}
    by_name: dict[str, list[dict]] = defaultdict(list)
    for (key, district), pts in groups.items():
        lon = statistics.median(p["lon"] for p in pts)
        lat = statistics.median(p["lat"] for p in pts)
        entry = {"lon": round(lon, 7), "lat": round(lat, 7), "district_name": district, "n": len(pts)}
        by_key[(key, district)] = entry
        by_name[key].append(entry)
    return by_key, by_name


LP_COLS = [
    "source", "source_id", "district_name", "community_name", "lon", "lat",
    "coord_precision", "coord_origin", "unit_price_yuan_sqm", "total_price_wan",
    "community_key", "location_key", "geo_level", "building_name", "building_seq", "match_method",
    "property_type",
]

CN_DIGITS = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def _as_int(v: Any) -> int | None:
    if v is None or v == "":
        return None
    try:
        return int(float(v))
    except Exception:
        return None


def cn_or_int(text: str | None) -> int | None:
    if not text:
        return None
    s = str(text).strip()
    if s.isdigit():
        return int(s)
    if "十" in s:
        a, _, b = s.partition("十")
        return (CN_DIGITS.get(a, 1) if a else 1) * 10 + (CN_DIGITS.get(b, 0) if b else 0)
    return CN_DIGITS.get(s)


def building_no(text: str | None) -> int | None:
    """Extract an explicit building number from '5号楼' / '五号楼' (标题或小区页楼栋名)."""
    m = re.search(r"(\d{1,3}|[一二三四五六七八九十]{1,3})\s*号楼", text or "")
    return cn_or_int(m.group(1)) if m else None


def load_community_geo() -> tuple[dict[str, dict], dict[str, list[dict]]]:
    """Fang xiaoqu (center + buildings) and Ke/Lianjia xiaoqu coordinates."""
    path = WORK / "db" / "geo_communities.sqlite3"
    communities: dict[str, dict] = {}
    buildings: dict[str, list[dict]] = defaultdict(list)
    if not path.exists():
        return communities, buildings
    gc = sqlite3.connect(path, timeout=15)
    gc.row_factory = sqlite3.Row
    try:
        for r in gc.execute("SELECT * FROM community_geo"):
            communities[r["key"]] = dict(r)
    except sqlite3.Error:
        pass
    try:
        for r in gc.execute("SELECT * FROM building_geo ORDER BY community_key, seq"):
            buildings[r["community_key"]].append(dict(r))
    except sqlite3.Error:
        pass
    gc.close()
    return communities, buildings


def _type_compatible(a: Any, b: Any) -> bool:
    if not a or not b:
        return False
    a, b = str(a), str(b)
    if a == b:
        return True
    if "别墅" in a or "别墅" in b:
        return "别墅" in a and "别墅" in b
    if "板" in a and "板" in b:
        return True
    if "塔" in a and "塔" in b:
        return True
    return False


def build_points(con: sqlite3.Connection, gaz: dict[tuple[str, str], dict], by_name: dict[str, list[dict]]) -> dict:
    """Assign EVERY listing to a map location.

    Priority:
      1) building: community has Fang building coordinates; assign by title 'N号楼' when
         present, else by matching 总层数 / 建成年份 / 建筑类型 (inferred, not official).
      2) community: Ke/Lianjia xiaoqu coordinates or Fang xiaoqu/gazetteer community point.
      3) business_area centroid: unmatched listings with a known 商圈 median.
      4) district centroid: last-resort fallback so no listing is left off the map.
    """
    communities, buildings = load_community_geo()
    direct: dict[tuple[str, str], str] = {}
    for key, c in communities.items():
        if c.get("source") in ("ke", "lianjia") and c.get("community_id"):
            direct[(c["source"], str(c["community_id"]))] = key
    name_index: dict[tuple[str, str], list[str]] = defaultdict(list)
    for key, c in communities.items():
        if c.get("name") and c.get("district"):
            name_index[(str(c["district"]), normalize_name(c["name"]))].append(key)

    def pick_community(source: str, cid: Any, district: str | None, cname: str) -> str | None:
        if source in ("ke", "lianjia") and cid:
            k = direct.get((source, str(cid)))
            if k:
                return k
        norm = normalize_name(cname or "")
        if not norm:
            return None
        if district:
            cands = list(name_index.get((district, norm), []))
        else:
            cands = [k for (d, n), ks in name_index.items() if n == norm for k in ks]
        if not cands:
            return None

        def score(k: str) -> int:
            c = communities[k]
            return (2 if c.get("source") == "fang" and buildings.get(k) else 0) + (1 if buildings.get(k) else 0)

        cands.sort(key=lambda k: (-score(k), k))
        return cands[0]

    bnum: dict[str, dict[int, dict]] = defaultdict(dict)
    for key, bs in buildings.items():
        for b in bs:
            n = building_no(b.get("name"))
            if n is not None and n not in bnum[key]:
                bnum[key][n] = b

    rows = con.execute("SELECT * FROM listings ORDER BY source, source_id").fetchall()
    assign_counts: dict[tuple[str, int], int] = defaultdict(int)
    pending: list[tuple[sqlite3.Row, dict]] = []
    assigned_geo: list[tuple[str, str, float, float]] = []
    out: list[tuple] = []
    stats: Counter[str] = Counter()

    def base_rec(r: sqlite3.Row) -> dict:
        return {
            "source": r["source"], "source_id": r["source_id"], "district_name": r["district_name"],
            "community_name": r["community_name"], "unit_price_yuan_sqm": r["unit_price_yuan_sqm"],
            "total_price_wan": r["total_price_wan"],
            "community_key": f"{r['district_name']}|{normalize_name(r['community_name'] or '')}",
            "property_type": r["property_type"] or "ershoufang",
        }

    for r in rows:
        district = r["district_name"] if r["district_name"] not in (None, "", "未标注") else None
        cname = r["community_name"] or ""
        rec = base_rec(r)
        if r["property_type"] == "xinfang":
            # New-house projects carry their own WGS84 (converted at build time) project coordinates
            # from the detail page; they are NOT second-hand communities/buildings.
            try:
                extra = json.loads(r["extra_json"] or "{}")
            except Exception:
                extra = {}
            lon, lat = extra.get("_lon"), extra.get("_lat")
            if isinstance(lon, (int, float)) and isinstance(lat, (int, float)) and 112.0 < lon < 115.5 and 33.8 < lat < 35.6:
                peer = extra.get("coord_matched")
                rec.update(
                    lon=round(float(lon), 7), lat=round(float(lat), 7),
                    coord_precision=("project_peer_coord" if peer else "project_detail_coord"),
                    coord_origin=(f"xinfang_peer_match_from_{peer}" if peer else f"xinfang_{r['source']}_detail_geo"),
                    location_key=f"xf:{r['source']}:{r['source_id']}", geo_level="project",
                    building_name=None, building_seq=None, match_method="project_point",
                )
                out.append(tuple(rec[k] for k in LP_COLS))
                stats["project"] += 1
                assigned_geo.append((district or "", r["business_area"] or "", rec["lon"], rec["lat"]))
                continue
            # No project coordinate: never attach a new-house project to a second-hand community/building.
            pending.append((r, rec))
            continue
        ckey = pick_community(r["source"], r["community_id"], district, cname)
        if ckey:
            c = communities[ckey]
            if not district:
                district = c.get("district") or None
            bs = buildings.get(ckey) or []
            if bs:
                chosen = None
                method = "roundrobin"
                hint = building_no(r["title"])
                if hint is not None:
                    chosen = bnum[ckey].get(hint)
                    if chosen:
                        method = "title"
                if chosen is None:
                    scored: list[tuple[int, dict]] = []
                    lf, ly, lt = _as_int(r["total_floors"]), _as_int(r["build_year"]), r["building_type"]
                    for b in bs:
                        s = 0
                        bf, by = _as_int(b.get("floors")), _as_int(b.get("build_year"))
                        if lf and bf:
                            s += 3 if lf == bf else -2
                        if ly and by:
                            s += 2 if ly == by else -1
                        if lt and b.get("building_type"):
                            s += 1 if _type_compatible(lt, b["building_type"]) else 0
                        scored.append((s, b))
                    best = max(s for s, _ in scored)
                    cands = [b for s, b in scored if s == best]
                    method = "attrs" if best > 0 else "roundrobin"
                    h = int(hashlib.md5(f"{r['source']}:{r['source_id']}".encode("utf-8")).hexdigest()[:10], 16)
                    chosen = min(cands, key=lambda b: (assign_counts[(ckey, int(b["seq"]))], (h + int(b["seq"])) % max(1, len(cands))))
                assign_counts[(ckey, int(chosen["seq"]))] += 1
                lon, lat = chosen["wgs84_lng"], chosen["wgs84_lat"]
                rec.update(
                    lon=lon, lat=lat, coord_precision=f"building_inferred_{method}",
                    coord_origin=f"building_from_{chosen.get('source') or 'fang_loudong_api'}",
                    location_key=f"b:{ckey}:{chosen['seq']}", geo_level="building",
                    building_name=chosen.get("name"), building_seq=int(chosen["seq"]), match_method=method,
                )
                out.append(tuple(rec[k] for k in LP_COLS))
                stats["building"] += 1
                stats[f"building_{method}"] += 1
                assigned_geo.append((district or c.get("district") or "", c.get("business_area") or r["business_area"] or "", lon, lat))
                continue
            # No real building coordinates: if the community page reports 楼栋总数, lay out
            # clearly-labelled approximate building slots around the community centre so
            # listings in a large community are still grouped per building.
            bc = _as_int(c.get("building_count")) or 0
            if bc > 0:
                n_slots = min(bc, 120)
                hint = building_no(r["title"])
                seq = hint if (hint and 1 <= hint <= n_slots) else None
                if seq is None:
                    h = int(hashlib.md5(f"{r['source']}:{r['source_id']}".encode("utf-8")).hexdigest()[:10], 16)
                    seq = min(range(1, n_slots + 1), key=lambda s: (assign_counts[(ckey, s)], (h + s) % max(1, n_slots)))
                assign_counts[(ckey, seq)] += 1
                cols = math.ceil(math.sqrt(n_slots))
                rows_n = math.ceil(n_slots / cols)
                row = (seq - 1) // cols
                col = (seq - 1) % cols
                lon = round(c["wgs84_lng"] + (col - (cols - 1) / 2) * 0.00036, 7)
                lat = round(c["wgs84_lat"] + ((rows_n - 1) / 2 - row) * 0.00028, 7)
                rec.update(
                    lon=lon, lat=lat, coord_precision="building_approx_slot",
                    coord_origin="synthetic_building_slots_from_building_count",
                    location_key=f"b:{ckey}:v{seq}", geo_level="building",
                    building_name=f"楼栋位 {seq}（近似）", building_seq=seq, match_method="synthetic",
                )
                out.append(tuple(rec[k] for k in LP_COLS))
                stats["building_synthetic"] += 1
                assigned_geo.append((district or c.get("district") or "", c.get("business_area") or r["business_area"] or "", lon, lat))
                continue
            if c.get("wgs84_lng") is not None:
                lon, lat = c["wgs84_lng"], c["wgs84_lat"]
                rec.update(
                    lon=lon, lat=lat, coord_precision="community_centroid_xiaoqu",
                    coord_origin=f"{c.get('source')}_xiaoqu", location_key=f"c:{ckey}", geo_level="community",
                    building_name=None, building_seq=None, match_method="community",
                )
                out.append(tuple(rec[k] for k in LP_COLS))
                stats["community_xiaoqu"] += 1
                assigned_geo.append((district or c.get("district") or "", c.get("business_area") or r["business_area"] or "", lon, lat))
                continue

        # Fang-detail community centroid (gazetteer)
        norm = normalize_name(cname)
        g = None
        if len(norm) >= 2:
            if district:
                g = gaz.get((norm, district))
            elif len(by_name.get(norm, [])) == 1:
                g = by_name[norm][0]
        if g:
            lon, lat = g["lon"], g["lat"]
            rec.update(
                lon=lon, lat=lat, coord_precision="community_centroid_from_matched_fang_details",
                coord_origin="fang_community_gazetteer", location_key=f"c:gaz:{district or ''}|{norm}",
                geo_level="community", building_name=None, building_seq=None, match_method="gazetteer",
            )
            out.append(tuple(rec[k] for k in LP_COLS))
            stats["community_gaz"] += 1
            assigned_geo.append((district or g.get("district_name") or "", r["business_area"] or "", lon, lat))
            continue
        pending.append((r, rec))

    # Fallback centroids for listings whose community is not geolocated.
    area_pts: dict[tuple[str, str], list[tuple[float, float]]] = defaultdict(list)
    for d, a, lon, lat in assigned_geo:
        if d and a:
            area_pts[(d, normalize_name(a))].append((lon, lat))
    for key, c in communities.items():
        if c.get("wgs84_lng") is not None and c.get("district") and c.get("business_area"):
            area_pts[(str(c["district"]), normalize_name(c["business_area"]))].append((c["wgs84_lng"], c["wgs84_lat"]))
    district_pts: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for (d, _a), pts in area_pts.items():
        district_pts[d].extend(pts)
    for (norm, d), g in gaz.items():
        if d:
            district_pts[d].append((g["lon"], g["lat"]))
    area_name_map: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for (d, a) in area_pts:
        area_name_map[a].append((d, a))

    def median_pt(pts: list[tuple[float, float]]) -> tuple[float, float]:
        return (round(statistics.median(p[0] for p in pts), 7), round(statistics.median(p[1] for p in pts), 7))

    for r, rec in pending:
        district = r["district_name"] if r["district_name"] not in (None, "", "未标注") else None
        area = normalize_name(r["business_area"] or "")
        d = district
        akey = None
        if area and district and (district, area) in area_pts:
            akey = (district, area)
        elif area and not district and len(area_name_map.get(area, [])) == 1:
            akey = area_name_map[area][0]
            d = akey[0]
        if akey and area_pts.get(akey):
            lon, lat = median_pt(area_pts[akey])
            rec.update(
                lon=lon, lat=lat, coord_precision="business_area_centroid",
                coord_origin="community_or_resolved_business_area_median", location_key=f"a:{akey[0]}|{akey[1]}",
                geo_level="business_area", building_name=None, building_seq=None, match_method="fallback_area",
            )
            stats["fallback_area"] += 1
        else:
            dkey = d or "郑州市"
            pts = district_pts.get(dkey) or []
            lon, lat = median_pt(pts) if pts else (113.63, 34.75)
            rec.update(
                lon=lon, lat=lat, coord_precision="district_centroid",
                coord_origin="resolved_community_district_median" if pts else "city_center_fallback",
                location_key=f"d:{dkey}", geo_level="district", building_name=None, building_seq=None,
                match_method="fallback_district",
            )
            stats["fallback_district"] += 1
        if district is None and d:
            rec["district_name"] = d
            rec["community_key"] = f"{d}|{normalize_name(r['community_name'] or '')}"
        out.append(tuple(rec[k] for k in LP_COLS))

    con.executemany(
        f"INSERT OR REPLACE INTO listing_points ({','.join(LP_COLS)}) VALUES ({','.join('?' for _ in LP_COLS)})",
        out,
    )
    con.commit()
    return dict(stats)


def fill_unknown_districts(con: sqlite3.Connection, by_name: dict[str, list[dict]]) -> int:
    """Use a uniquely matching Fang-detail community to fill an omitted district label."""
    updates: list[tuple[str, str, str]] = []
    for r in con.execute(
        "SELECT source,source_id,community_name,district_name FROM listings WHERE district_name IS NULL OR district_name IN ('','未标注')"
    ):
        key = normalize_name(r["community_name"])
        candidates = by_name.get(key, [])
        districts = {x["district_name"] for x in candidates if x.get("district_name")}
        if len(districts) == 1:
            updates.append((next(iter(districts)), r["source"], r["source_id"]))
    if updates:
        con.executemany("UPDATE listings SET district_name=? WHERE source=? AND source_id=?", updates)
        con.commit()
    return len(updates)


def clean_community_names(con: sqlite3.Connection) -> int:
    """Repair a handful of list cards whose fallback community field captured the full page text."""
    changed = 0
    for r in con.execute(
        "SELECT source,source_id,community_name FROM listings WHERE community_name IS NOT NULL AND (length(community_name)>30 OR community_name LIKE '%,%' OR community_name LIKE '%APP%')"
    ).fetchall():
        raw = r["community_name"] or ""
        candidates = re.findall(r"小区\s*([^\s，,。]{2,30})", raw)
        new = clean(candidates[-1]) if candidates else ""
        if not new:
            m = re.search(r"郑州.*?([\u4e00-\u9fa5A-Za-z0-9·]{2,20})二手房", raw)
            if m:
                new = clean(m.group(1))
        if new and len(new) <= 30:
            con.execute("UPDATE listings SET community_name=? WHERE source=? AND source_id=?", (new, r["source"], r["source_id"]))
            changed += 1
    con.commit()
    return changed


ZZ_DISTRICT_HINTS = [
    ("经开", "经开区"), ("经济开发", "经开区"), ("郑东", "郑东新区"), ("高新", "高新区"),
    ("惠济", "惠济区"), ("金水", "金水区"), ("二七", "二七区"), ("中原", "中原区"),
    ("管城", "管城回族区"), ("航空港", "航空港区"), ("上街", "上街区"), ("中牟", "中牟县"),
    ("新郑", "新郑市"), ("荥阳", "荥阳市"), ("新密", "新密市"), ("登封", "登封市"), ("巩义", "巩义市"),
    ("滨河国际新城", "经开区"), ("恒大绿洲", "经开区"),
]
OUT_CITIES = ["开封", "新乡", "洛阳", "许昌", "焦作", "周口", "平顶山", "安阳", "鹤壁", "濮阳", "漯河",
              "三门峡", "南阳", "商丘", "信阳", "驻马店", "济源"]


def clean_xinfang(con: sqlite3.Connection) -> dict:
    """Keep only Zhengzhou new-house projects; drop out-of-city projects that Beike's city list mixes in
    (开封/新乡/洛阳 etc.) and fill missing districts from the project address / business area."""
    stats = Counter()
    deletes: list[tuple] = []
    updates: list[tuple] = []
    valid = {d["name"] for d in ALL_DISTRICTS}
    for r in con.execute(
        "SELECT source,source_id,district_name,business_area,tags_json,extra_json FROM listings WHERE property_type='xinfang'"
    ).fetchall():
        try:
            ex = json.loads(r["extra_json"] or "{}")
        except Exception:
            ex = {}
        addr = str(ex.get("address") or "") + " " + str(ex.get("sales_address") or "") + " " + str(ex.get("region_text") or "")
        tags = str(r["tags_json"] or "")
        hit = None
        for city in OUT_CITIES:
            if (city + "楼盘") in tags or (city + "市") in addr or (city + "楼盘") in addr:
                hit = city
                break
        if hit or r["district_name"] in ("郑州周边",):
            deletes.append((r["source"], r["source_id"]))
            stats["dropped_out_of_city"] += 1
            continue
        district = r["district_name"]
        if district not in valid:
            guess = None
            hay = addr + " " + str(r["business_area"] or "")
            for short, full in ZZ_DISTRICT_HINTS:
                if short in hay:
                    guess = full
                    break
            if guess:
                updates.append((guess, r["source"], r["source_id"]))
                stats["district_inferred"] += 1
            else:
                stats["district_unknown"] += 1
    if deletes:
        con.executemany("DELETE FROM listings WHERE source=? AND source_id=?", deletes)
    if updates:
        con.executemany("UPDATE listings SET district_name=? WHERE source=? AND source_id=?", updates)
    con.commit()
    return dict(stats)


def enrich_xinfang_coords(con: sqlite3.Connection) -> dict:
    """Convert new-house project coordinates to WGS84 and fill missing points from peer portals.

    The four new-house detail pages publish Baidu BD-09 coordinates (same convention as Fang's
    second-hand detail markers; verified empirically: xinfang points sit ~+0.0127° lon / +0.0045° lat
    from WGS84 community coordinates).  They are converted BD-09 → GCJ-02 → WGS-84 before entering
    the map.  Rows that still lack coordinates may reuse a unique same-name project from another
    portal (district must match when both have one); such points are explicitly flagged
    `coord_matched` and shown as inferred in the UI.
    """
    rows = con.execute(
        "SELECT source,source_id,title,district_name,extra_json FROM listings WHERE property_type='xinfang'"
    ).fetchall()
    exs: dict[tuple[str, str], dict] = {}
    changed: set[tuple[str, str]] = set()
    converted = 0
    have: dict[tuple[str, str], dict] = {}
    by_name: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        try:
            ex = json.loads(r["extra_json"] or "{}")
        except Exception:
            ex = {}
        if not isinstance(ex, dict):
            ex = {}
        lon, lat = ex.get("_lon"), ex.get("_lat")
        if isinstance(lon, (int, float)) and isinstance(lat, (int, float)):
            if ex.get("coord_sys") != "bd09_to_wgs84":
                wlon, wlat = bd09_to_wgs84(float(lon), float(lat))
                ex["source_bd09_lon"], ex["source_bd09_lat"] = float(lon), float(lat)
                ex["_lon"], ex["_lat"] = round(wlon, 7), round(wlat, 7)
                ex["coord_sys"] = "bd09_to_wgs84"
                ex.pop("coord_matched", None)
                ex.pop("coord_match_note", None)
                converted += 1
            changed.add((r["source"], r["source_id"]))
        exs[(r["source"], r["source_id"])] = ex
    for r in rows:
        key = (r["source"], r["source_id"])
        ex = exs[key]
        lon, lat = ex.get("_lon"), ex.get("_lat")
        if not (isinstance(lon, (int, float)) and isinstance(lat, (int, float))):
            continue
        norm = normalize_name(r["title"] or "")
        if len(norm) < 2:
            continue
        item = {"lon": float(lon), "lat": float(lat), "source": r["source"], "district": r["district_name"] or "",
                "source_id": r["source_id"], "name": r["title"]}
        by_name[norm].append(item)
        if r["district_name"]:
            have[(norm, r["district_name"])] = item
    matched = unmatched = 0
    for r in rows:
        key = (r["source"], r["source_id"])
        ex = exs[key]
        if isinstance(ex.get("_lon"), (int, float)) and isinstance(ex.get("_lat"), (int, float)):
            continue
        norm = normalize_name(r["title"] or "")
        if len(norm) < 2:
            continue
        cand = None
        if r["district_name"] and (norm, r["district_name"]) in have:
            cand = have[(norm, r["district_name"])]
        elif len(by_name.get(norm, [])) == 1:
            cand = by_name[norm][0]
        if not cand:
            unmatched += 1
            continue
        ex["_lon"], ex["_lat"] = round(cand["lon"], 7), round(cand["lat"], 7)
        ex["coord_sys"] = "bd09_to_wgs84"
        ex["coord_matched"] = cand["source"]
        ex["coord_match_note"] = f"按同名楼盘匹配 {cand['source']}:{cand['source_id']} 详情坐标（已转 WGS84；推断，不是本来源页面坐标）"
        changed.add(key)
        matched += 1
    updates = [(json.dumps(exs[k], ensure_ascii=False), k[0], k[1]) for k in changed if exs.get(k)]
    if updates:
        con.executemany("UPDATE listings SET extra_json=? WHERE source=? AND source_id=?", updates)
        con.commit()
    return {"converted_bd09": converted, "matched": matched, "unmatched": unmatched, "coord_index": len(by_name)}


def safe_price(v: float | None, low: float = PRICE_BAND_LOW, high: float = PRICE_BAND_HIGH) -> float | None:
    return float(v) if v is not None and low <= v <= high else None


def _safe_json_obj(text: Any) -> dict:
    try:
        v = json.loads(text or "{}")
        return v if isinstance(v, dict) else {}
    except Exception:
        return {}


def build_communities(con: sqlite3.Connection, gaz: dict[tuple[str, str], dict], by_name: dict[str, list[dict]]) -> None:
    communities, buildings = load_community_geo()
    geo_name: dict[tuple[str, str], dict] = {}
    for key, c in communities.items():
        if not (c.get("name") and c.get("district") and c.get("wgs84_lng") is not None):
            continue
        k = (str(c["district"]), normalize_name(c["name"]))
        score = (1 if buildings.get(key) else 0, 1 if c.get("source") == "fang" else 0)
        old = geo_name.get(k)
        if old is None or score > old["_score"]:
            geo_name[k] = {"lon": round(c["wgs84_lng"], 7), "lat": round(c["wgs84_lat"], 7), "precision": "community_centroid_xiaoqu", "_score": score}
    geo_by_name: dict[str, list[dict]] = defaultdict(list)
    for (_d, n), v in geo_name.items():
        geo_by_name[n].append(v)
    groups: dict[str, list[sqlite3.Row]] = defaultdict(list)
    for r in con.execute(
        "SELECT source,source_id,community_name,district_name,unit_price_yuan_sqm,total_price_wan,area_sqm,"
        "layout,orientation,tags_json,price_quality FROM listings WHERE property_type='ershoufang'"
    ):
        name = clean(r["community_name"])
        if not name:
            continue
        groups[f"{r['district_name']}|{normalize_name(name)}"].append(r)
    for key, rows in groups.items():
        district = rows[0]["district_name"]
        display = Counter(clean(x["community_name"]) for x in rows).most_common(1)[0][0]
        # Statistics use the unified quality band; record counts still include
        # every listing in the community so counts reconcile with the master table.
        units = [
            float(x["unit_price_yuan_sqm"]) for x in rows
            if x["unit_price_yuan_sqm"] is not None
            and PRICE_BAND_LOW <= float(x["unit_price_yuan_sqm"]) <= PRICE_BAND_HIGH
            and (x["price_quality"] or "") not in PRICE_EXCLUDED_QUALITIES
        ]
        totals = [
            safe_price(x["total_price_wan"], 5, 50000) for x in rows
            if (x["price_quality"] or "") not in PRICE_EXCLUDED_QUALITIES
        ]
        totals = [x for x in totals if x is not None]
        areas = [x["area_sqm"] for x in rows if x["area_sqm"] and 5 <= x["area_sqm"] <= 2000]
        layouts = Counter(x["layout"] for x in rows if x["layout"])
        tags: Counter[str] = Counter()
        for x in rows:
            try:
                for t in json.loads(x["tags_json"] or "[]"):
                    if t:
                        tags[t] += 1
            except Exception:
                pass
        orientations = Counter(x["orientation"] for x in rows if x["orientation"])
        norm = normalize_name(display)
        g = geo_name.get((district, norm)) if district else None
        if not g and (not district or district == "未标注") and len(geo_by_name.get(norm, [])) == 1:
            g = geo_by_name[norm][0]
        if not g:
            g = gaz.get((norm, district))
        if not g and (not district or district == "未标注") and len(by_name.get(norm, [])) == 1:
            g = by_name[norm][0]
        sample = rows[0]
        src_counts = Counter(x["source"] for x in rows)
        con.execute(
            """INSERT OR REPLACE INTO community_summary
            (community_key,display_name,district_name,listing_count,source_count,source_counts,
             avg_unit_price,median_unit_price,avg_total_wan,median_total_wan,avg_area,min_area,max_area,
             top_layouts,top_tags,top_orientations,lon,lat,coord_precision,sample_source,sample_source_id)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                key, display, district, len(rows), len(src_counts),
                json.dumps(src_counts, ensure_ascii=False),
                round(statistics.mean(units), 1) if units else None,
                round(statistics.median(units), 1) if units else None,
                round(statistics.mean(totals), 2) if totals else None,
                round(statistics.median(totals), 2) if totals else None,
                round(statistics.mean(areas), 2) if areas else None,
                min(areas) if areas else None, max(areas) if areas else None,
                json.dumps(layouts.most_common(5), ensure_ascii=False),
                json.dumps(tags.most_common(8), ensure_ascii=False),
                json.dumps(orientations.most_common(4), ensure_ascii=False),
                g["lon"] if g else None, g["lat"] if g else None,
                (g.get("precision") or "community_centroid_from_fang_detail_map_markers") if g else None,
                sample["source"], sample["source_id"],
            ),
        )
    con.commit()


def build_summaries(con: sqlite3.Connection) -> None:
    # District summary includes every district observed, with canonical ten
    # urban units listed first by the API/UI.
    order = {d["name"]: d["short"] for d in ALL_DISTRICTS}
    rows = con.execute("SELECT district_name FROM listings GROUP BY district_name").fetchall()
    for (district,) in rows:
        if not district:
            continue
        ls = con.execute(
            "SELECT COUNT(*) n, COUNT(DISTINCT source) srcs, COUNT(DISTINCT CASE WHEN property_type='ershoufang' THEN community_name END) comms FROM listings WHERE district_name=?",
            (district,),
        ).fetchone()
        prices = [r[0] for r in con.execute(
            "SELECT unit_price_yuan_sqm FROM listings WHERE district_name=? AND " + price_valid_sql(),
            (district,),
        )]
        latest = con.execute(
            "SELECT period,value FROM price_trends WHERE scope=? AND metric='reference_price' ORDER BY period DESC LIMIT 1",
            (district,),
        ).fetchone()
        prev = con.execute(
            "SELECT value FROM price_trends WHERE scope=? AND metric='reference_price' ORDER BY period DESC LIMIT 1 OFFSET 1",
            (district,),
        ).fetchone()
        mom = ((latest[1] / prev[0] - 1) * 100) if latest and prev and prev[0] else None
        srcs = {r[0]: r[1] for r in con.execute("SELECT source,COUNT(*) FROM listings WHERE district_name=? GROUP BY source", (district,))}
        n_esf = con.execute("SELECT COUNT(*) FROM listings WHERE district_name=? AND property_type='ershoufang'", (district,)).fetchone()[0]
        n_xf = con.execute("SELECT COUNT(*) FROM listings WHERE district_name=? AND property_type='xinfang'", (district,)).fetchone()[0]
        n_points = con.execute("SELECT COUNT(*) FROM price_trends WHERE scope=? AND metric='reference_price'", (district,)).fetchone()[0]
        con.execute(
            """INSERT OR REPLACE INTO district_summary
            (district_name,short_name,listing_count,community_count,avg_unit_price,median_unit_price,
             latest_reference_price,reference_mom_pct,reference_period,price_points,sources_json,
             ershoufang_count,xinfang_count)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                district, order.get(district, district), ls["n"], ls["comms"],
                round(statistics.mean(prices), 1) if prices else None,
                round(statistics.median(prices), 1) if prices else None,
                latest[1] if latest else None, round(mom, 2) if mom is not None else None,
                latest[0] if latest else None, n_points, json.dumps(srcs, ensure_ascii=False),
                n_esf, n_xf,
            ),
        )
    access = {
        "ke": "用户登录态下全量采集（按区县→板块→商圈→地铁→总价/户型/面积/朝向/楼层拆分，单查询 ≤100 页）；列表卡片字段，未逐条抓取详情/坐标",
        "lianjia": "用户登录态下全量采集（单查询上限 33 页，按总价/户型/面积/朝向/楼层拆分）；列表卡片字段，未逐条抓取详情/坐标",
        "fang": "移动端公开列表默认排序快照；详情页抓取 7,276/7,495（219 页失败跳过），其中 7,271 条含 WGS84 坐标",
        "anjuke": "用户登录态下按 区县→房型→单价→面积 自适应拆分采集二手房列表（单查询上限 3000 条/50 页）；列表卡片字段（户型/面积/朝向/楼层/总层数/建造年份/小区/商圈/总价/单价/标签），未抓详情页",
    }
    for s, count, comms, cap in con.execute(
        "SELECT source,COUNT(*),COUNT(DISTINCT community_name),MAX(captured_at) FROM listings GROUP BY source"
    ):
        with_xy = con.execute("SELECT COUNT(*) FROM listing_points WHERE source=?", (s,)).fetchone()[0]
        con.execute(
            "INSERT OR REPLACE INTO source_summary VALUES (?,?,?,?,?,?,?,?)",
            (
                s, count, comms, with_xy, cap, access.get(s, ""),
                con.execute("SELECT COUNT(*) FROM listings WHERE source=? AND property_type='ershoufang'", (s,)).fetchone()[0],
                con.execute("SELECT COUNT(*) FROM listings WHERE source=? AND property_type='xinfang'", (s,)).fetchone()[0],
            ),
        )
    con.commit()


def create_fts(con: sqlite3.Connection) -> None:
    try:
        con.execute(
            """CREATE VIRTUAL TABLE listings_fts USING fts5(
                source UNINDEXED, source_id UNINDEXED, title, community_name,
                district_name, business_area, layout, tags, tokenize='trigram'
            )"""
        )
        con.execute(
            """INSERT INTO listings_fts(source,source_id,title,community_name,district_name,business_area,layout,tags)
            SELECT source,source_id,coalesce(title,''),coalesce(community_name,''),coalesce(district_name,''),
                   coalesce(business_area,''),coalesce(layout,''),coalesce(tags_json,'')
            FROM listings"""
        )
        con.commit()
        print("FTS5 trigram index built", flush=True)
    except Exception as exc:
        print("WARN FTS5 unavailable:", exc, flush=True)
        con.execute("DROP TABLE IF EXISTS listings_fts")
        con.execute("CREATE TABLE listings_fts (source,source_id,title,community_name,district_name,business_area,layout,tags)")
        con.commit()


def export_csv_gz(con: sqlite3.Connection, table: str, path: Path, columns: list[str] | None = None, bom: bool = False) -> int:
    cur = con.execute(f"SELECT * FROM {table}")
    cols = columns or [d[0] for d in cur.description]
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with gzip.open(path, "wt", encoding="utf-8-sig" if bom else "utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for row in cur:
            w.writerow(["" if v is None else v for v in row])
            n += 1
    return n


def geojson_from_points(con: sqlite3.Connection, table: str, out: Path, props: list[str]) -> int:
    rows = con.execute(f"SELECT * FROM {table} WHERE lon IS NOT NULL AND lat IS NOT NULL").fetchall()
    cols = [d[0] for d in con.execute(f"SELECT * FROM {table} LIMIT 0").description]
    feats = []
    for row in rows:
        d = dict(zip(cols, row))
        feats.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [d["lon"], d["lat"]]},
            "properties": {k: d.get(k) for k in props},
        })
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"type": "FeatureCollection", "name": table, "features": feats}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return len(feats)


def build_map_locations(con: sqlite3.Connection, out: Path) -> int:
    """Aggregate every listing into unique map locations (building / community / area / district)."""
    valid = price_valid_sql("l")
    rows = con.execute(
        f"""SELECT p.location_key, MAX(p.lon) lon, MAX(p.lat) lat,
                  MAX(p.geo_level) geo_level, MAX(p.coord_precision) coord_precision, MAX(p.match_method) match_method,
                  MAX(p.community_key) community_key,
                  CASE WHEN MAX(p.geo_level) IN ('business_area','district') THEN NULL ELSE MAX(p.community_name) END AS community_name,
                  MAX(p.building_name) building_name, MAX(p.district_name) district_name, MAX(l.business_area) business_area,
                  COUNT(*) n,
                  AVG(CASE WHEN {valid} THEN l.unit_price_yuan_sqm END) avg_price,
                  MIN(CASE WHEN {valid} THEN l.unit_price_yuan_sqm END) min_price,
                  MAX(CASE WHEN {valid} THEN l.unit_price_yuan_sqm END) max_price,
                  SUM(CASE WHEN {valid} THEN 1 ELSE 0 END) valid_n,
                  COUNT(DISTINCT l.source) src_count,
                  SUM(CASE WHEN l.property_type='xinfang' THEN 1 ELSE 0 END) n_xinfang,
                  SUM(CASE WHEN l.property_type='ershoufang' THEN 1 ELSE 0 END) n_ershoufang,
                  MIN(l.source) sample_source, MIN(l.source_id) sample_source_id, MIN(l.title) sample_title
           FROM listing_points p JOIN listings l ON l.source=p.source AND l.source_id=p.source_id
           WHERE p.lon IS NOT NULL AND p.lat IS NOT NULL AND p.location_key IS NOT NULL
           GROUP BY p.location_key ORDER BY n DESC"""
    ).fetchall()
    feats = []
    for r in rows:
        feats.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]},
            "properties": {
                "location_key": r["location_key"], "count": r["n"],
                "avg_unit_price": round(r["avg_price"], 1) if r["avg_price"] is not None else None,
                "min_unit_price": r["min_price"], "max_unit_price": r["max_price"], "source_count": r["src_count"],
                "valid_price_count": r["valid_n"],
                "n_xinfang": r["n_xinfang"], "n_ershoufang": r["n_ershoufang"],
                "geo_level": r["geo_level"], "coord_precision": r["coord_precision"], "match_method": r["match_method"],
                "community_key": r["community_key"], "community_name": r["community_name"], "building_name": r["building_name"],
                "district_name": r["district_name"], "business_area": r["business_area"],
                "sample_source": r["sample_source"], "sample_source_id": r["sample_source_id"], "sample_title": r["sample_title"],
            },
        })
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"type": "FeatureCollection", "name": "zz_map_locations", "features": feats}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return len(feats)


def web_exports(con: sqlite3.Connection, summary: dict) -> None:
    web = DATA / "web"
    web.mkdir(parents=True, exist_ok=True)
    # Slim sample for offline opening / an immediate first paint.  The live API
    # serves the full unified SQLite table.
    samples: list[dict] = []
    per_district = 30
    for d in URBAN_DISTRICTS:
        rows = con.execute(
            """SELECT l.source,l.source_id,l.url,l.title,l.community_name,l.district_name,l.business_area,
                      l.total_price_wan,l.unit_price_yuan_sqm,l.layout,l.area_sqm,l.tags_json,
                      l.property_type,l.build_year,l.house_age,l.orientation,l.floor_desc,l.total_floors,
                      l.decoration,l.building_type,l.follow_count,l.publish_age_text,l.extra_json,l.price_quality,
                      p.lon,p.lat,p.coord_precision
               FROM listings l LEFT JOIN listing_points p ON p.source=l.source AND p.source_id=l.source_id
               WHERE l.district_name=? ORDER BY CASE WHEN p.lon IS NOT NULL THEN 0 ELSE 1 END, l.source, l.list_page, l.rowid LIMIT ?""",
            (d["name"], per_district),
        ).fetchall()
        for r in rows:
            tags = []
            try:
                tags = json.loads(r["tags_json"] or "[]")
            except Exception:
                pass
            samples.append({
                "source": r["source"], "id": r["source_id"], "url": r["url"], "title": r["title"],
                "community": r["community_name"], "district": r["district_name"],
                "business": r["business_area"], "total_price": r["total_price_wan"],
                "unit_price": r["unit_price_yuan_sqm"], "layout": r["layout"],
                "area": r["area_sqm"], "tags": tags, "lon": r["lon"], "lat": r["lat"],
                "precision": r["coord_precision"],
                "property_type": r["property_type"], "build_year": r["build_year"], "house_age": r["house_age"],
                "orientation": r["orientation"], "floor_desc": r["floor_desc"], "total_floors": r["total_floors"],
                "decoration": r["decoration"], "building_type": r["building_type"], "follow_count": r["follow_count"],
                "publish_age_text": r["publish_age_text"], "extra": _safe_json_obj(r["extra_json"]),
                "price_quality": r["price_quality"],
            })
    # Add detail-rich / geocoded records from other sources where available.
    extra = con.execute(
        """SELECT l.source,l.source_id,l.url,l.title,l.community_name,l.district_name,l.business_area,
                  l.total_price_wan,l.unit_price_yuan_sqm,l.layout,l.area_sqm,l.tags_json,
                  l.property_type,l.build_year,l.house_age,l.orientation,l.floor_desc,l.total_floors,
                  l.decoration,l.building_type,l.follow_count,l.publish_age_text,l.extra_json,l.price_quality,
                  p.lon,p.lat,p.coord_precision
           FROM listing_points p JOIN listings l ON l.source=p.source AND l.source_id=p.source_id
           WHERE l.source IN ('ke','lianjia','anjuke') OR (l.source='fang' AND p.coord_origin='fang_detail_map_marker')
           LIMIT 900"""
    ).fetchall()
    seen = {(x["source"], x["id"]) for x in samples}
    for r in extra:
        if (r["source"], r["source_id"]) in seen:
            continue
        tags = []
        try:
            tags = json.loads(r["tags_json"] or "[]")
        except Exception:
            pass
        samples.append({
            "source": r["source"], "id": r["source_id"], "url": r["url"], "title": r["title"],
            "community": r["community_name"], "district": r["district_name"],
            "business": r["business_area"], "total_price": r["total_price_wan"],
            "unit_price": r["unit_price_yuan_sqm"], "layout": r["layout"],
            "area": r["area_sqm"], "tags": tags, "lon": r["lon"], "lat": r["lat"],
            "precision": r["coord_precision"],
            "property_type": r["property_type"], "build_year": r["build_year"], "house_age": r["house_age"],
            "orientation": r["orientation"], "floor_desc": r["floor_desc"], "total_floors": r["total_floors"],
            "decoration": r["decoration"], "building_type": r["building_type"], "follow_count": r["follow_count"],
            "publish_age_text": r["publish_age_text"], "extra": _safe_json_obj(r["extra_json"]),
            "price_quality": r["price_quality"],
        })
    districts = []
    for d in URBAN_DISTRICTS:
        row = con.execute("SELECT * FROM district_summary WHERE district_name=?", (d["name"],)).fetchone()
        if row:
            districts.append(dict(zip([c[0] for c in con.execute("SELECT * FROM district_summary LIMIT 0").description], row)))
    trends = [dict(zip(["source", "scope", "period", "metric", "value", "unit"], r)) for r in con.execute(
        "SELECT source,scope,period,metric,value,unit FROM price_trends ORDER BY scope,period"
    )]
    bootstrap = {"summary": summary, "districts": districts, "trends": trends, "samples": samples, "offline_sample": True}
    (web / "bootstrap.js").write_text("window.ZZ_BOOTSTRAP = " + json.dumps(bootstrap, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")
    print("web bootstrap samples", len(samples), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-csv", action="store_true")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    target = WORK / "db" / "zz_property.sqlite3"
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(target) + suffix)
        if p.exists():
            p.unlink()
    con = sqlite3.connect(target)
    con.row_factory = sqlite3.Row
    make_schema(con)
    sources = attach_sources(con)
    if not sources:
        raise SystemExit("No source databases found")
    copy_sources(con, sources)
    print("listings merged", con.execute("SELECT COUNT(*) FROM listings").fetchone()[0], "sources", sources, flush=True)
    print("malformed community names repaired", clean_community_names(con), flush=True)
    print("new-house cleaning", clean_xinfang(con), flush=True)
    dq = apply_data_quality(con)
    print(
        "data quality",
        json.dumps({
            "xinfang_price_fixed": len(dq["xinfang_price_fixed"]),
            "anjuke_scale_fixed": len(dq["anjuke_scale_fixed"]),
            "anjuke_unresolved": len(dq["anjuke_unresolved"]),
            "suspect_flagged": len(dq["suspect_flagged"]),
            "low_price_flagged": dq["low_price_flagged"],
            "quality_counts": dq["quality_counts"],
        }, ensure_ascii=False),
        flush=True,
    )
    gaz, by_name = build_gazetteer(con)
    print("gazetteer communities", len(gaz), flush=True)
    filled = fill_unknown_districts(con, by_name)
    print("unknown district labels filled from unique gazetteer matches", filled, flush=True)
    enr = enrich_and_house_age(con)
    print("build_year / house_age enrichment", json.dumps(enr, ensure_ascii=False), flush=True)
    xf_coords = enrich_xinfang_coords(con)
    print("new-house coordinate peer matching", json.dumps(xf_coords, ensure_ascii=False), flush=True)
    print("property types", {r[0]: r[1] for r in con.execute("SELECT property_type, COUNT(*) FROM listings GROUP BY property_type")}, flush=True)
    point_stats = build_points(con, gaz, by_name)
    print("listing geo levels", json.dumps(point_stats, ensure_ascii=False), flush=True)
    build_communities(con, gaz, by_name)
    build_summaries(con)
    # One asking-price observation per listing index card, useful for a dated
    # baseline even where detail history is not publicly visible.
    con.execute(
        """INSERT OR IGNORE INTO price_history(source,source_id,observed_at,total_price_wan,unit_price_yuan_sqm,kind,evidence_url,raw_path)
        SELECT source,source_id,captured_at,total_price_wan,unit_price_yuan_sqm,'asking_list_card',url,raw_path FROM listings"""
    )
    con.commit()
    create_fts(con)
    n_ml = build_map_locations(con, DATA / "geo" / "zz_map_locations.geojson")
    print("map locations", n_ml, flush=True)
    build_subway_mapping(con)
    counts = {
        "listings": con.execute("SELECT COUNT(*) FROM listings").fetchone()[0],
        "ershoufang": con.execute("SELECT COUNT(*) FROM listings WHERE property_type='ershoufang'").fetchone()[0],
        "xinfang": con.execute("SELECT COUNT(*) FROM listings WHERE property_type='xinfang'").fetchone()[0],
        "communities": con.execute("SELECT COUNT(*) FROM community_summary").fetchone()[0],
        "listing_points": con.execute("SELECT COUNT(*) FROM listing_points").fetchone()[0],
        "map_locations": n_ml,
        "fang_details": con.execute("SELECT COUNT(*) FROM fang_details").fetchone()[0],
        "fang_detail_coords": con.execute("SELECT COUNT(*) FROM fang_details WHERE wgs84_lng IS NOT NULL").fetchone()[0],
        "price_trend_points": con.execute("SELECT COUNT(*) FROM price_trends").fetchone()[0],
        "price_history_rows": con.execute("SELECT COUNT(*) FROM price_history").fetchone()[0],
        "raw_archived_files": sum(1 for _ in (ROOT / "raw").rglob("*.gz")) + sum(1 for _ in (ROOT / "raw").rglob("*.png")),
    }
    latest_capture = con.execute("SELECT MAX(captured_at) FROM listings").fetchone()[0]
    latest_trend_capture = con.execute("SELECT MAX(captured_at) FROM price_trends").fetchone()[0]
    known_esf_years = con.execute(
        "SELECT COUNT(*) FROM listings WHERE property_type='ershoufang' AND build_year IS NOT NULL"
    ).fetchone()[0]
    known_all_years = con.execute("SELECT COUNT(*) FROM listings WHERE build_year IS NOT NULL").fetchone()[0]
    future_year_rows = con.execute("SELECT COUNT(*) FROM listings WHERE build_year > ?", (REFERENCE_YEAR,)).fetchone()[0]
    build_quality = {
        "reference_year": REFERENCE_YEAR,
        "min_plausible_build_year": MIN_PLAUSIBLE_BUILD_YEAR,
        "ershoufang_with_build_year": known_esf_years,
        "all_with_build_year": known_all_years,
        "future_year_rows_kept": future_year_rows,
        "xiaoqu_placeholder_profiles": enr.get("xiaoqu_years_below_floor", 0),
        "xiaoqu_placeholder_rows": enr.get("xiaoqu_placeholder_rows", 0),
        "xiaoqu_placeholder_recovered": enr.get("xiaoqu_placeholder_recovered", 0),
        "xiaoqu_placeholder_remaining_unknown": enr.get("xiaoqu_placeholder_remaining_unknown", 0),
        "invalid_source_year_cleared": enr.get("invalid_build_year_cleared", 0),
        "build_year_source_inferred_total": enr.get("year_from_peer", 0) + enr.get("year_from_xiaoqu", 0),
    }
    price_quality_summary = {
        "version": dq["version"],
        "reference_year": REFERENCE_YEAR,
        "price_band_yuan_sqm": [PRICE_BAND_LOW, PRICE_BAND_HIGH],
        "excluded_price_quality": list(PRICE_EXCLUDED_QUALITIES),
        "quality_counts": dq["quality_counts"],
        "price_corrections_total": len(dq["xinfang_price_fixed"]) + len(dq["anjuke_scale_fixed"]),
        "xinfang_total_only_fixed": sum(1 for x in dq["xinfang_price_fixed"] if x["correction_type"] == "total_only"),
        "xinfang_total_range_fixed": sum(1 for x in dq["xinfang_price_fixed"] if x["correction_type"] == "total_range"),
        "anjuke_scale_fixed": len(dq["anjuke_scale_fixed"]),
        "suspect_price_rows": len(dq["suspect_flagged"]),
        "low_price_rows": dq["low_price_flagged"],
    }
    summary = {
        "title": "郑州房产地理信息快照", "captured_at": now_iso(),
        "latest_listing_captured_at": latest_capture,
        "latest_price_trend_captured_at": latest_trend_capture,
        "reference_year": REFERENCE_YEAR,
        "coverage": "郑州市域（贝壳/链家为用户登录后全量采集，房天下为移动端默认排序快照，安居客为用户登录后按区县/房型/单价/面积拆分采集）；含二手房挂牌与新房楼盘两类；重点展示六区四功能区（金水、二七、中原、管城、惠济、上街、郑东新区、高新、经开、航空港）",
        "counts": counts,
        "sources": [dict(r) for r in con.execute("SELECT * FROM source_summary")],
        "property_types": {"ershoufang": "二手房挂牌（按套）", "xinfang": "新房楼盘（按项目；价格为参考均价/起价，非单套挂牌）"},
        "notes": [
            "挂牌价/参考价来自第三方网站，并非成交价或官方评估价。",
            "贝壳/链家二手房为用户登录后按拆分查询全量采集（贝壳单查询 ≤100 页，链家单查询 ≤33 页）；房天下为移动端默认排序快照；安居客二手房为用户登录后按区县→房型→单价→面积自适应拆分采集（单查询上限 3000 条/50 页）。",
            "新房（property_type=xinfang）来自贝壳新房、链家新房、房天下新房、安居客新房楼盘列表：每个楼盘一条记录，均价/总价为门户参考价或起价，不是单套挂牌；建筑年代取交房年份（无交房则取开盘年份），房龄按 0 年计。",
            f"房源类型：property_type=ershoufang（二手房）/ xinfang（新房）；房龄 house_age = {REFERENCE_YEAR} - build_year（二手房，单位年；新房恒为 0）。部分链家/房天下房源的建筑年代由同小区档案或其他来源推断，extra_json.build_year_source 标注来源；建筑年代低于 {MIN_PLAUSIBLE_BUILD_YEAR} 的源值按无效处理。",
            f"数据质量（{dq['version']} 核查）：单价统计区间为 {PRICE_BAND_LOW:,}–{PRICE_BAND_HIGH:,} 元/㎡；价格异常但无法可靠修正的挂牌标记 price_quality='suspect'，单价低于统计下限的二手房标记 'low'，均保留原值但不纳入均价/中位数；已修正的记录标记 'corrected' 并在 extra_json.price_raw_* 保存原始值。",
            "行情序列为房天下公开参考均价（2024-01 至 2026-12，抓取于 2026-12-30）；2026-12 为月末前的月内读数；成交量月度序列仅在原始页面有非零值时入库，因此不是每个口径都有 36 个月。",
            "本次重建时间晚于最新房源抓取时间；房源/价格数据仍为 2026-12-30 至 2026-12-31 的快照，未绕过登录或验证码重新抓取。",
            "全部房源均已分配地图位置：优先房天下小区页的真实楼栋坐标（按标题栋号或总层数/建成年份/建筑类型推断归属楼栋，building_inferred_*，非官方楼栋号）；其次小区坐标（房天下小区页/贝壳·链家小区页）；再按商圈、区县质心兜底。",
            "房天下详情页地图标点由 BD-09 转 WGS-84；贝壳/链家列表卡片本身不含坐标。楼栋/小区位置仅用于聚合展示与检索，不代表宗地、楼栋测绘边界或门牌。",
        ],
        "data_quality": {
            "version": dq["version"],
            "checked_at": dq["version"],
            "price_band_yuan_sqm": [PRICE_BAND_LOW, PRICE_BAND_HIGH],
            "excluded_price_quality": list(PRICE_EXCLUDED_QUALITIES),
            "quality_counts": dq["quality_counts"],
            "price_corrections": price_quality_summary,
            "build_year": build_quality,
            "audit_report": "work/ui_check/data_quality_audit.json",
        },
    }
    (DATA / "zz_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    # Exports
    if not args.skip_csv:
        n_l = export_csv_gz(con, "listings", DATA / "zz_listings.csv.gz", bom=True)
        n_c = export_csv_gz(con, "community_summary", DATA / "zz_communities.csv.gz", bom=True)
        n_t = export_csv_gz(con, "price_trends", DATA / "zz_price_trends.csv.gz", bom=True)
        n_h = export_csv_gz(con, "price_history", DATA / "zz_price_history.csv.gz", bom=True)
        print("CSV exports", n_l, n_c, n_t, n_h, flush=True)
    n_gp = geojson_from_points(
        con, "listing_points", DATA / "geo" / "zz_property_points.geojson",
        ["source", "source_id", "district_name", "community_name", "unit_price_yuan_sqm", "total_price_wan", "coord_precision", "coord_origin", "location_key", "geo_level", "building_name", "match_method", "property_type"],
    )
    n_gc = geojson_from_points(
        con, "community_summary", DATA / "geo" / "zz_community_points.geojson",
        ["community_key", "display_name", "district_name", "listing_count", "avg_unit_price", "median_unit_price", "avg_area", "lon", "lat", "coord_precision"],
    )
    print("GeoJSON points", n_gp, n_gc, "| map locations", n_ml, flush=True)
    # Write web screenshot metadata if screenshots exist.  Rich captions come
    # from the capture manifest; any unlisted PNG is still kept with a fallback.
    manifest_shots = {}
    shot_manifest_path = WORK / "logs" / "screenshot_manifest.json"
    if shot_manifest_path.exists():
        try:
            manifest_shots = {x["file"]: x for x in json.loads(shot_manifest_path.read_text(encoding="utf-8"))}
        except Exception:
            manifest_shots = {}
    shots = []
    shot_dir = ROOT / "raw" / "screenshots"
    if shot_dir.exists():
        for p in sorted(shot_dir.glob("*.png")):
            info = dict(manifest_shots.get(p.name, {}))
            info.update({"file": p.name, "url": f"/screenshots/{p.name}", "bytes": p.stat().st_size})
            info.setdefault("title", p.stem)
            info.setdefault("kind", "detail" if p.name.startswith("detail_") else "list")
            shots.append(info)
    (DATA / "web" / "screenshots.json").write_text(json.dumps(shots, ensure_ascii=False, indent=2), encoding="utf-8")
    # Map source-page screenshots to their exact listing (source:source_id).  The
    # compressed capture manifest (listing_screenshots.json) takes precedence;
    # archived detail PNGs are only a fallback.  The map UI adds local data-card
    # snapshots for listings without a real screenshot so every row has 3 images.
    listing_shots = build_listing_shots()
    print("listing screenshots mapping", len(listing_shots), flush=True)
    web_exports(con, summary)
    # Refresh SQLite planner statistics after all data and indexes are present.
    con.execute("ANALYZE")
    con.commit()
    con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    con.close()
    # Copy a checkpointed single-file database for deliverables.
    shutil.copy2(target, DATA / "zz_property.sqlite3")
    # Zoom-aware map aggregates (lightweight street price bubbles).  Kept out
    # of build_dataset's core transaction so a failure here cannot corrupt the
    # main database/exports.
    try:
        subprocess.run([sys.executable, str(ROOT / "scripts" / "build_zoom_aggregates.py")], check=True)
    except Exception as exc:
        print("WARN could not build street zoom aggregates:", exc, flush=True)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
