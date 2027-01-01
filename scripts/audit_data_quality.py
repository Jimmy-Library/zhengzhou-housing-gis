"""Read-only data-quality audit for the 2027-01-01 repaired snapshot.

Writes ``work/ui_check/data_quality_audit.json``.  The script recomputes the
aggregate layers from the final SQLite database, compares the exported
GeoJSON/CSV/bootstrap files, and checks every correction/flag against the
snapshot-level rules in ``data_quality.py``.  Exit code is non-zero if any
assertion fails.
"""
from __future__ import annotations

import csv
import gzip
import json
import math
import sqlite3
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from common import DATA, REFERENCE_YEAR, ROOT, WORK, clean, normalize_name, read_gz
from data_quality import (
    MIN_PLAUSIBLE_BUILD_YEAR,
    PRICE_BAND_HIGH,
    PRICE_BAND_LOW,
    QUALITY_VERSION,
    SUSPECT_PRICE_ROWS,
    price_valid_sql,
)

DB = DATA / "zz_property.sqlite3"
BACKUP = WORK / "backup" / "20270101_data_quality" / "zz_property.sqlite3"
OUT = WORK / "ui_check" / "data_quality_audit.json"

ANJUKE_FACTORS = {
    "R2080418971769864": (10000, 5.0, 1995.0),
    "R2889974676446219": (10000, 5.0, 1995.0),
    "S3189942097847304": (10000, 5.0, 1995.0),
    "R4610539438119946": (1000, 20.0, 10995.0),
    "R4655147728953350": (1000, 16.8, 7149.0),
    "S4663633723055114": (1000, 16.8, 7149.0),
    "R4653297719876611": (1000, 39.8, 5400.0),
    "R4840179447489546": (1000, 68.0, 5050.0),
    "S4844528814287876": (1000, 68.0, 5050.0),
    "R4793604237896714": (100, 108.95, 8387.0),
    "R4815175717561359": (100, 86.75, 7917.0),
    "S3567318776947712": (100, 86.75, 7917.0),
}

XINFANG_TOTAL_ONLY = {
    ("ke", "hxylfbkpax"): 42.5,
    ("ke", "bldar"): 62.0,
    ("fang", "2510162673"): 67.0,
    ("fang", "2510148789"): 180.0,
    ("fang", "2510157385"): 420.0,
}


def close(a: Any, b: Any, tol: float = 0.06) -> bool:
    if a is None or b is None:
        return a is None and b is None
    try:
        return abs(float(a) - float(b)) <= tol
    except (TypeError, ValueError):
        return False


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    report: dict[str, Any] = {
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "quality_version": QUALITY_VERSION,
        "database": str(DB.relative_to(ROOT)),
        "reference_year": REFERENCE_YEAR,
        "price_band_yuan_sqm": [PRICE_BAND_LOW, PRICE_BAND_HIGH],
        "checks": {},
        "failures": [],
    }
    checks: dict[str, dict] = report["checks"]

    def check(name: str, ok: bool, detail: Any = None) -> None:
        checks[name] = {"ok": bool(ok), "detail": detail}
        if not ok:
            report["failures"].append(name)

    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row

    def q(sql: str, params: tuple | list = ()) -> list[dict]:
        return [dict(r) for r in con.execute(sql, params)]

    def one(sql: str, params: tuple | list = ()):
        return con.execute(sql, params).fetchone()[0]

    # ---------------- snapshot counts / integrity ----------------
    counts = {
        "listings": one("SELECT COUNT(*) FROM listings"),
        "ershoufang": one("SELECT COUNT(*) FROM listings WHERE property_type='ershoufang'"),
        "xinfang": one("SELECT COUNT(*) FROM listings WHERE property_type='xinfang'"),
        "listing_points": one("SELECT COUNT(*) FROM listing_points"),
        "communities": one("SELECT COUNT(*) FROM community_summary"),
        "districts": one("SELECT COUNT(*) FROM district_summary"),
        "price_trend_points": one("SELECT COUNT(*) FROM price_trends"),
        "price_history_rows": one("SELECT COUNT(*) FROM price_history"),
        "fang_details": one("SELECT COUNT(*) FROM fang_details"),
        "indexes": one("SELECT COUNT(*) FROM sqlite_master WHERE type='index' AND name NOT LIKE 'sqlite_%'"),
        "subway_rows": one("SELECT COUNT(*) FROM listing_subway"),
    }
    report["counts"] = counts
    check("snapshot_counts", counts["listings"] == 368427 and counts["ershoufang"] == 367564
          and counts["xinfang"] == 863 and counts["listing_points"] == 368427
          and counts["communities"] == 10883 and counts["districts"] == 17
          and counts["price_trend_points"] == 685 and counts["price_history_rows"] == 376827
          and counts["fang_details"] == 7276, counts)
    check("db_indexes_30", counts["indexes"] == 30, counts["indexes"])
    quick = one("PRAGMA quick_check")
    check("sqlite_quick_check_ok", quick == "ok", quick)
    report["db_quick_check"] = quick

    summary = json.loads((DATA / "zz_summary.json").read_text(encoding="utf-8"))
    report["summary_captured_at"] = summary.get("captured_at")
    report["summary_count_checks"] = {
        k: summary.get("counts", {}).get(k) == v
        for k, v in counts.items() if k in summary.get("counts", {})
    }
    check("summary_counts_match_db",
          all(summary.get("counts", {}).get(k) == counts[k] for k in
              ["listings", "ershoufang", "xinfang", "communities", "listing_points",
               "fang_details", "price_trend_points", "price_history_rows"]),
          summary.get("counts"))
    check("summary_quality_metadata",
          summary.get("reference_year") == REFERENCE_YEAR
          and summary.get("data_quality", {}).get("quality_counts", {}).get("corrected") == 18
          and summary.get("data_quality", {}).get("quality_counts", {}).get("suspect") == 13
          and summary.get("data_quality", {}).get("quality_counts", {}).get("low") == 158,
          summary.get("data_quality", {}).get("quality_counts"))

    # ---------------- price quality flags ----------------
    quality_counts = {r["price_quality"] or "": r["n"] for r in q(
        "SELECT price_quality, COUNT(*) n FROM listings GROUP BY price_quality")}
    report["price_quality_counts"] = quality_counts
    check("quality_flags_counts",
          quality_counts == {"": 368238, "corrected": 18, "suspect": 13, "low": 158},
          quality_counts)

    corrected = q(
        """SELECT source,source_id,property_type,title,community_name,district_name,
                  total_price_wan,unit_price_yuan_sqm,price_quality,extra_json
           FROM listings WHERE price_quality='corrected' ORDER BY source,source_id""")
    report["price_corrections"] = []
    for r in corrected:
        ex = json.loads(r.pop("extra_json") or "{}")
        report["price_corrections"].append({**r, "correction": ex.get("price_correction"),
                                            "factor": ex.get("price_correction_factor"),
                                            "raw_total": ex.get("price_raw_total_wan", ex.get("price_raw_total_price_wan")),
                                            "raw_unit": ex.get("price_raw_unit_price_yuan_sqm")})
    check("corrected_count_18", len(corrected) == 18, len(corrected))
    check("corrected_anjuke_12", sum(1 for r in corrected if r["source"] == "anjuke") == 12,
          sum(1 for r in corrected if r["source"] == "anjuke"))
    check("corrected_xinfang_6", sum(1 for r in corrected if r["property_type"] == "xinfang") == 6,
          sum(1 for r in corrected if r["property_type"] == "xinfang"))

    # Anjuke scale corrections: expected factor and result.
    aj_rows = {r["source_id"]: r for r in q(
        """SELECT source_id,total_price_wan,unit_price_yuan_sqm,extra_json,title
           FROM listings WHERE source='anjuke' AND price_quality='corrected'""")}
    aj_errors = []
    for sid, (factor, expected_total, expected_unit) in ANJUKE_FACTORS.items():
        r = aj_rows.get(sid)
        if not r:
            aj_errors.append({"source_id": sid, "error": "missing"})
            continue
        ex = json.loads(r["extra_json"] or "{}")
        if (not close(r["total_price_wan"], expected_total, 0.011)
                or not close(r["unit_price_yuan_sqm"], expected_unit, 0.6)
                or ex.get("price_correction_factor") != factor
                or ex.get("price_raw_unit_price_yuan_sqm") is None):
            aj_errors.append({"source_id": sid, "row": r, "ex": {
                "factor": ex.get("price_correction_factor"),
                "raw": ex.get("price_raw_unit_price_yuan_sqm")}})
    check("anjuke_12_corrected_values", not aj_errors, aj_errors)
    title_evidence = q("SELECT source_id,title FROM listings WHERE source='anjuke' AND source_id='R2889974676446219'")
    check("anjuke_title_5wan_evidence", bool(title_evidence) and "5万" in title_evidence[0]["title"],
          title_evidence)
    report["anjuke_corrections"] = [
        {"source_id": sid, "factor": f, "total_price_wan": t, "unit_price_yuan_sqm": u}
        for sid, (f, t, u) in ANJUKE_FACTORS.items()
    ]

    # New-house total-only and recommendation-block total corrections.
    xf_rows = {(r["source"], r["source_id"]): r for r in q(
        """SELECT source,source_id,title,total_price_wan,unit_price_yuan_sqm,extra_json
           FROM listings WHERE property_type='xinfang'""")}
    xf_errors = []
    for (src, sid), expected_total in XINFANG_TOTAL_ONLY.items():
        r = xf_rows.get((src, sid))
        if not r:
            xf_errors.append({"key": f"{src}:{sid}", "error": "missing"})
            continue
        ex = json.loads(r["extra_json"] or "{}")
        if (not close(r["total_price_wan"], expected_total, 0.011)
                or r["unit_price_yuan_sqm"] is not None
                or not ex.get("total_price_range")
                or ex.get("price_raw_unit_price_yuan_sqm") is None):
            xf_errors.append({"key": f"{src}:{sid}", "row": r, "range": ex.get("total_price_range")})
    check("xinfang_5_total_only_fixed", not xf_errors, xf_errors)
    xf_h = xf_rows.get(("ke", "hytywabnzl"))
    check("xinfang_hytywabnzl_total_450",
          bool(xf_h) and xf_h["source"] == "ke" and close(xf_h["total_price_wan"], 450.0, 0.01)
          and close(xf_h["unit_price_yuan_sqm"], 15000.0, 0.01)
          and json.loads(xf_h["extra_json"] or "{}").get("total_price_range") == "450万/套起",
          {k: xf_h[k] for k in ("total_price_wan", "unit_price_yuan_sqm")} if xf_h else None)
    xf_counts = {
        "total_non_null": sum(1 for r in xf_rows.values() if r["total_price_wan"] is not None),
        "unit_non_null": sum(1 for r in xf_rows.values() if r["unit_price_yuan_sqm"] is not None),
        "both": sum(1 for r in xf_rows.values() if r["total_price_wan"] is not None and r["unit_price_yuan_sqm"] is not None),
        "total_only": sum(1 for r in xf_rows.values() if r["total_price_wan"] is not None and r["unit_price_yuan_sqm"] is None),
        "unit_only": sum(1 for r in xf_rows.values() if r["total_price_wan"] is None and r["unit_price_yuan_sqm"] is not None),
        "neither": sum(1 for r in xf_rows.values() if r["total_price_wan"] is None and r["unit_price_yuan_sqm"] is None),
    }
    report["xinfang_price_counts"] = xf_counts
    check("xinfang_price_counts",
          xf_counts == {"total_non_null": 401, "unit_non_null": 722, "both": 396,
                        "total_only": 5, "unit_only": 326, "neither": 136}, xf_counts)

    # Suspect rows stay visible with raw values and are excluded from aggregates.
    suspect_rows = {(r["source"], r["source_id"]): r for r in q(
        """SELECT source,source_id,total_price_wan,unit_price_yuan_sqm,extra_json
           FROM listings WHERE price_quality='suspect'""")}
    suspect_errors = []
    for (src, sid), (total, unit, _reason) in SUSPECT_PRICE_ROWS.items():
        r = suspect_rows.get((src, sid))
        if not r or not close(r["total_price_wan"], total, 0.011) \
                or not close(r["unit_price_yuan_sqm"], unit, 0.6):
            suspect_errors.append({"key": f"{src}:{sid}", "row": r})
    check("suspect_13_raw_values", len(suspect_rows) == 13 and not suspect_errors,
          {"count": len(suspect_rows), "errors": suspect_errors})
    low_count = quality_counts.get("low", 0)
    unflagged_low = one(
        "SELECT COUNT(*) FROM listings WHERE property_type='ershoufang' AND unit_price_yuan_sqm IS NOT NULL "
        "AND unit_price_yuan_sqm < ? AND COALESCE(price_quality,'') <> 'low'", (PRICE_BAND_LOW,))
    check("low_band_all_flagged", low_count == 158 and unflagged_low == 0, {"low": low_count, "unflagged": unflagged_low})
    extreme_unit = one("SELECT COUNT(*) FROM listings WHERE unit_price_yuan_sqm >= 500000")
    extreme_total = one("SELECT COUNT(*) FROM listings WHERE total_price_wan >= 10000")
    over_band = one("SELECT COUNT(*) FROM listings WHERE unit_price_yuan_sqm > ? AND COALESCE(price_quality,'') NOT IN ('suspect','low')", (PRICE_BAND_HIGH,))
    check("no_extreme_price_values_after_repair",
          extreme_unit == 0 and extreme_total == 0 and over_band == 0,
          {"unit_ge_500000": extreme_unit, "total_ge_10000": extreme_total, "over_band_unflagged": over_band})
    report["low_price_by_source"] = q(
        "SELECT source,COUNT(*) n,MIN(unit_price_yuan_sqm) mn,MAX(unit_price_yuan_sqm) mx "
        "FROM listings WHERE price_quality='low' GROUP BY source ORDER BY source")
    report["low_price_examples"] = q(
        "SELECT source,source_id,title,total_price_wan,unit_price_yuan_sqm FROM listings "
        "WHERE price_quality='low' ORDER BY unit_price_yuan_sqm ASC LIMIT 8")

    # ---------------- build_year / house_age ----------------
    by_type = {r["property_type"]: r for r in q(
        """SELECT property_type,COUNT(*) n,SUM(build_year IS NOT NULL) known,
                  SUM(house_age IS NULL) age_null,MIN(house_age) age_min,MAX(house_age) age_max
           FROM listings GROUP BY property_type""")}
    report["build_year_house_age"] = by_type
    check("build_year_coverage",
          by_type["ershoufang"]["known"] == 364608 and by_type["xinfang"]["known"] == 392
          and by_type["ershoufang"]["age_null"] == 2956,
          {k: dict(v) for k, v in by_type.items()})
    no_bad_year = one("SELECT COUNT(*) FROM listings WHERE build_year IN (1905,1915)")
    check("no_1905_1915_years", no_bad_year == 0, no_bad_year)
    formula_bad = one(
        """SELECT COUNT(*) FROM listings WHERE property_type='ershoufang' AND build_year IS NOT NULL
           AND house_age IS NOT (CASE WHEN ? - build_year < 0 THEN 0 WHEN ? - build_year > 120 THEN 120 ELSE ? - build_year END)""",
        (REFERENCE_YEAR, REFERENCE_YEAR, REFERENCE_YEAR))
    xf_age_bad = one("SELECT COUNT(*) FROM listings WHERE property_type='xinfang' AND house_age IS NOT 0")
    check("house_age_reference_2027", formula_bad == 0 and xf_age_bad == 0,
          {"ershoufang_formula_bad": formula_bad, "xinfang_age_bad": xf_age_bad})
    future = {
        "gt_2026": q("SELECT property_type,COUNT(*) n FROM listings WHERE build_year > 2026 GROUP BY property_type"),
        "gt_2027": q("SELECT property_type,COUNT(*) n FROM listings WHERE build_year > 2027 GROUP BY property_type"),
        "by_year": q("SELECT property_type,build_year,COUNT(*) n FROM listings WHERE build_year > 2026 GROUP BY property_type,build_year ORDER BY build_year,property_type"),
    }
    report["future_build_years"] = future
    check("future_build_years_retained", sum(x["n"] for x in future["gt_2026"]) == 185,
          future["gt_2026"])
    row_1915 = q(
        """SELECT source,source_id,title,community_name,build_year,house_age,extra_json
           FROM listings WHERE source='anjuke' AND source_id='R4122349481040911'""")
    r1915 = row_1915[0] if row_1915 else None
    ex1915 = json.loads(r1915.pop("extra_json") or "{}") if r1915 else {}
    report["row_1915_to_peer"] = {**(r1915 or {}), "build_year_raw": ex1915.get("build_year_raw"),
                                  "build_year_quality": ex1915.get("build_year_quality"),
                                  "build_year_source": ex1915.get("build_year_source")}
    check("1915_row_handled",
          bool(r1915) and ex1915.get("build_year_raw") == 1915
          and r1915["build_year"] not in (None, 1915) and r1915["house_age"] == REFERENCE_YEAR - r1915["build_year"],
          report["row_1915_to_peer"])

    old_1905 = []
    if BACKUP.exists():
        old = sqlite3.connect(f"file:{BACKUP}?mode=ro", uri=True)
        old.row_factory = sqlite3.Row
        old_1905 = [(r["source"], r["source_id"]) for r in old.execute(
            "SELECT source,source_id FROM listings WHERE build_year=1905")]
        old.close()
        current = {(r["source"], r["source_id"]): r["build_year"] for r in q(
            "SELECT source,source_id,build_year FROM listings WHERE build_year IS NOT NULL")}
        recovered = sum(1 for k in old_1905 if k in current)
        report["old_1905_audit"] = {
            "old_rows": len(old_1905), "recovered_with_valid_year": recovered,
            "remaining_unknown": len(old_1905) - recovered,
            "backup": str(BACKUP.relative_to(ROOT)),
        }
        check("old_1905_rows_recovered",
              len(old_1905) == 2256 and recovered == 2239 and len(old_1905) - recovered == 17,
              report["old_1905_audit"])
    else:
        report["old_1905_audit"] = {"backup": "missing — skipped"}

    # ---------------- community / district aggregates ----------------
    # District summaries recomputed from valid rows.
    ds_rows = {r["district_name"]: r for r in q("SELECT * FROM district_summary")}
    ds_errors = []
    for d, r in ds_rows.items():
        vals = [float(x[0]) for x in con.execute(
            "SELECT unit_price_yuan_sqm FROM listings WHERE district_name=? AND " + price_valid_sql(),
            (d,))]
        n_all = one("SELECT COUNT(*) FROM listings WHERE district_name=?", (d,))
        if (r["listing_count"] != n_all or not close(r["avg_unit_price"], statistics.mean(vals) if vals else None, 0.06)
                or not close(r["median_unit_price"], statistics.median(vals) if vals else None, 0.06)):
            ds_errors.append({"district": d, "summary": r, "recomputed": {
                "n": len(vals), "avg": statistics.mean(vals) if vals else None,
                "median": statistics.median(vals) if vals else None}})
    check("district_summary_matches_valid_rows", not ds_errors, ds_errors[:3])
    report["district_examples"] = {
        d: ds_rows.get(d) for d in ["上街区", "金水区", "郑东新区", "二七区"] if d in ds_rows}

    # Community summaries recomputed for every second-hand group.
    groups: dict[str, list[sqlite3.Row]] = defaultdict(list)
    for r in con.execute(
        "SELECT source,source_id,community_name,district_name,unit_price_yuan_sqm,total_price_wan,price_quality "
        "FROM listings WHERE property_type='ershoufang'"):
        name = clean(r["community_name"])
        if not name:
            continue
        groups[f"{r['district_name']}|{normalize_name(name)}"].append(r)
    comm_rows = {r["community_key"]: r for r in q("SELECT * FROM community_summary")}
    comm_errors = []
    for key, rows in groups.items():
        c = comm_rows.get(key)
        if not c:
            comm_errors.append({"key": key, "error": "missing summary"})
            continue
        units = [float(x["unit_price_yuan_sqm"]) for x in rows
                 if x["unit_price_yuan_sqm"] is not None
                 and PRICE_BAND_LOW <= float(x["unit_price_yuan_sqm"]) <= PRICE_BAND_HIGH
                 and (x["price_quality"] or "") not in ("suspect", "low")]
        totals = [float(x["total_price_wan"]) for x in rows
                  if x["total_price_wan"] is not None and 5 <= float(x["total_price_wan"]) <= 50000
                  and (x["price_quality"] or "") not in ("suspect", "low")]
        expected = {
            "listing_count": len(rows),
            "avg_unit_price": round(statistics.mean(units), 1) if units else None,
            "median_unit_price": round(statistics.median(units), 1) if units else None,
            "avg_total_wan": round(statistics.mean(totals), 2) if totals else None,
            "median_total_wan": round(statistics.median(totals), 2) if totals else None,
        }
        bad = [k for k, v in expected.items() if not close(c[k], v, 0.021)]
        if bad:
            comm_errors.append({"key": key, "bad_fields": bad, "summary": {k: c[k] for k in expected},
                                "recomputed": expected})
    check("community_summary_recomputed", not comm_errors,
          {"total_groups": len(groups), "errors": comm_errors[:3]})
    report["community_examples"] = {
        k: comm_rows.get(k) for k in ["金水区|关虎屯小区", "上街区|东方明珠", "中原区|方圆经纬",
                                      "中原区|锦艺国际华都欧尚", "金水区|瑞景花园"]
        if k in comm_rows}

    # Street aggregate GeoJSON: every feature recomputed from SQL and compared.
    street_geo = json.loads((DATA / "geo" / "zz_street_aggregates.geojson").read_text(encoding="utf-8"))
    street_feats = {f["properties"]["street_key"]: f["properties"] for f in street_geo.get("features", [])}
    valid_l = price_valid_sql("l")
    street_sql = {
        "s:" + f"{r['district_name']}|{r['business_area']}": r for r in q(
            f"""SELECT COALESCE(NULLIF(l.district_name,''),'未标注') district_name,
                       COALESCE(NULLIF(l.business_area,''),'未标注板块') business_area,
                       COUNT(*) n,
                       SUM(CASE WHEN {valid_l} THEN 1 ELSE 0 END) valid_n,
                       AVG(CASE WHEN {valid_l} THEN l.unit_price_yuan_sqm END) avg,
                       MIN(CASE WHEN {valid_l} THEN l.unit_price_yuan_sqm END) mn,
                       MAX(CASE WHEN {valid_l} THEN l.unit_price_yuan_sqm END) mx
                FROM listings l JOIN listing_points p ON p.source=l.source AND p.source_id=l.source_id
                WHERE p.lon IS NOT NULL AND p.lat IS NOT NULL AND l.unit_price_yuan_sqm IS NOT NULL
                GROUP BY 1,2""")
    }
    street_errors = []
    for key, props in street_feats.items():
        r = street_sql.get(key)
        if (not r or props["count"] != r["n"] or props.get("valid_price_count") != r["valid_n"]
                or not close(props["avg_unit_price"], r["avg"], 0.11)
                or not close(props["min_unit_price"], r["mn"], 0.11)
                or not close(props["max_unit_price"], r["mx"], 0.11)):
            street_errors.append({"key": key, "feature": props, "sql": r})
    check("street_geojson_matches_sql",
          len(street_feats) == 389 and not street_errors,
          {"features": len(street_feats), "errors": street_errors[:3]})
    street_band_bad = [
        k for k, p in street_feats.items()
        if p["avg_unit_price"] is None or not (PRICE_BAND_LOW <= p["avg_unit_price"] <= PRICE_BAND_HIGH)
        or p["min_unit_price"] is None or p["min_unit_price"] < PRICE_BAND_LOW
        or p["max_unit_price"] is None or p["max_unit_price"] > PRICE_BAND_HIGH
    ]
    check("street_geojson_price_band_only", not street_band_bad, street_band_bad[:8])
    report["street_examples"] = {
        k: street_feats.get(k) for k in ["s:上街区|济源路", "s:金水区|经三路", "s:金水区|花园路"] if k in street_feats}

    # Map location GeoJSON: every feature recomputed and compared.
    loc_geo = json.loads((DATA / "geo" / "zz_map_locations.geojson").read_text(encoding="utf-8"))
    loc_feats = {f["properties"]["location_key"]: f["properties"] for f in loc_geo.get("features", [])}
    counts["map_locations"] = len(loc_feats)
    check("summary_map_locations_matches_geojson",
          summary.get("counts", {}).get("map_locations") == len(loc_feats),
          {"summary": summary.get("counts", {}).get("map_locations"), "geojson": len(loc_feats)})
    valid_l = price_valid_sql("l")
    loc_sql = {
        r["location_key"]: r for r in q(
            f"""SELECT p.location_key, COUNT(*) n,
                       SUM(CASE WHEN {valid_l} THEN 1 ELSE 0 END) valid_n,
                       AVG(CASE WHEN {valid_l} THEN l.unit_price_yuan_sqm END) avg,
                       MIN(CASE WHEN {valid_l} THEN l.unit_price_yuan_sqm END) mn,
                       MAX(CASE WHEN {valid_l} THEN l.unit_price_yuan_sqm END) mx
                FROM listing_points p JOIN listings l ON l.source=p.source AND l.source_id=p.source_id
                WHERE p.lon IS NOT NULL AND p.lat IS NOT NULL AND p.location_key IS NOT NULL
                GROUP BY p.location_key""")
    }
    loc_errors = []
    for key, props in loc_feats.items():
        r = loc_sql.get(key)
        if (not r or props["count"] != r["n"] or props.get("valid_price_count") != r["valid_n"]
                or not close(props["avg_unit_price"], r["avg"], 0.11)
                or not close(props["min_unit_price"], r["mn"], 0.11)
                or not close(props["max_unit_price"], r["mx"], 0.11)):
            loc_errors.append({"key": key, "feature": {k: props.get(k) for k in
                                                       ("count", "valid_price_count", "avg_unit_price", "min_unit_price", "max_unit_price")}, "sql": r})
    check("map_locations_geojson_matches_sql",
          len(loc_feats) == 53773 and not loc_errors,
          {"features": len(loc_feats), "errors": loc_errors[:3]})
    loc_band_bad = [
        k for k, p in loc_feats.items()
        if (p.get("avg_unit_price") is not None and not (PRICE_BAND_LOW <= p["avg_unit_price"] <= PRICE_BAND_HIGH))
        or (p.get("min_unit_price") is not None and p["min_unit_price"] < PRICE_BAND_LOW)
        or (p.get("max_unit_price") is not None and p["max_unit_price"] > PRICE_BAND_HIGH)
    ]
    check("map_locations_price_band_only", not loc_band_bad, loc_band_bad[:8])
    report["location_examples"] = {
        k: loc_feats.get(k) for k in ["d:上街区", "b:ke:3320025411845889:v8", "b:fang:2510071509:39"] if k in loc_feats}
    report["location_max_stats"] = {
        "max_avg": max((p["avg_unit_price"] for p in loc_feats.values() if p.get("avg_unit_price") is not None), default=None),
        "max_max": max((p["max_unit_price"] for p in loc_feats.values() if p.get("max_unit_price") is not None), default=None),
    }

    # ---------------- CSV / bootstrap exports ----------------
    csv_path = DATA / "zz_listings.csv.gz"
    csv_n = 0
    csv_q = Counter()
    csv_bad_years = 0
    csv_extremes = 0
    sampled = {}
    with gzip.open(csv_path, "rt", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        header = reader.fieldnames or []
        for row in reader:
            csv_n += 1
            csv_q[row.get("price_quality") or ""] += 1
            if row.get("build_year") in ("1905", "1915"):
                csv_bad_years += 1
            try:
                if row.get("unit_price_yuan_sqm") and float(row["unit_price_yuan_sqm"]) >= 500000:
                    csv_extremes += 1
            except ValueError:
                pass
            sid = row.get("source_id")
            if sid in {"R2889974676446219", "hxylfbkpax", "R4438341053783051", "hytywabnzl"}:
                sampled[sid] = {k: row.get(k) for k in
                                ("source","source_id","total_price_wan","unit_price_yuan_sqm","price_quality","build_year")}
    report["csv"] = {"rows": csv_n, "quality_counts": dict(csv_q), "bad_years": csv_bad_years,
                     "extreme_unit_rows": csv_extremes, "sampled": sampled,
                     "has_price_quality_column": "price_quality" in header}
    check("csv_listings_export_matches_db",
          csv_n == 368427 and dict(csv_q) == quality_counts and csv_bad_years == 0
          and csv_extremes == 0 and "price_quality" in header, report["csv"])
    check("csv_sampled_values",
          sampled.get("R2889974676446219", {}).get("unit_price_yuan_sqm") == "1995.0"
          and sampled.get("hxylfbkpax", {}).get("total_price_wan") == "42.5"
          and sampled.get("hxylfbkpax", {}).get("unit_price_yuan_sqm") == ""
          and sampled.get("R4438341053783051", {}).get("price_quality") == "suspect"
          and sampled.get("hytywabnzl", {}).get("total_price_wan") == "450.0", sampled)

    boot_text = (DATA / "web" / "bootstrap.js").read_text(encoding="utf-8")
    boot = json.loads(boot_text.split("=", 1)[1].strip().rstrip(";"))
    boot_samples = boot.get("samples", [])
    boot_extreme = sum(1 for s in boot_samples if (s.get("unit_price") or 0) >= 500000 or (s.get("total_price") or 0) >= 10000)
    report["bootstrap"] = {
        "samples": len(boot_samples), "extreme_rows": boot_extreme,
        "quality_counts": {
            qv: sum(1 for s in boot_samples if s.get("price_quality") == qv or (s.get("extra") or {}).get("price_quality") == qv)
            for qv in ("corrected", "suspect", "low")
        },
        "has_summary_quality": "data_quality" in boot.get("summary", {}),
    }
    check("bootstrap_samples_clean", boot_extreme == 0 and "data_quality" in boot.get("summary", {}), report["bootstrap"])

    # ---------------- trends / freshness ----------------
    trend_rows = q("SELECT scope,period,metric,value,captured_at FROM price_trends")
    trend_map = {(r["scope"], r["period"], r["metric"]): float(r["value"]) for r in trend_rows}
    ref_by_scope: dict[str, list[tuple[str, float]]] = defaultdict(list)
    tx_scopes = Counter()
    for r in trend_rows:
        if r["metric"] == "reference_price":
            ref_by_scope[r["scope"]].append((r["period"], float(r["value"])))
        elif r["metric"] == "published_transactions":
            tx_scopes[r["scope"]] += 1
    ref_latest = {s: max(v)[0] for s, v in ref_by_scope.items()}
    report["price_trends"] = {
        "rows": len(trend_rows),
        "reference_rows": sum(len(v) for v in ref_by_scope.values()),
        "reference_scopes": {s: {"points": len(v), "latest": max(v)[0]} for s, v in sorted(ref_by_scope.items())},
        "published_transaction_rows": sum(tx_scopes.values()),
        "published_transaction_by_scope": dict(sorted(tx_scopes.items())),
        "captured_at_values": sorted({r["captured_at"] for r in trend_rows}),
    }
    tx_periods = {r["period"] for r in trend_rows if r["metric"] == "published_transactions"}
    report["price_trends"]["published_transaction_periods"] = sorted(tx_periods)
    check("trends_reference_36x11_latest_2026_12",
          len(trend_rows) == 685 and sum(len(v) for v in ref_by_scope.values()) == 396
          and len(ref_by_scope) == 11 and all(len(v) == 36 and max(v)[0] == "2026-12" for v in ref_by_scope.values()),
          {s: len(v) for s, v in ref_by_scope.items()})
    check("trends_transactions_source_zero_suppressed",
          sum(tx_scopes.values()) == 289 and "2026-12" not in tx_periods,
          {"rows": sum(tx_scopes.values()), "by_scope": dict(tx_scopes),
           "latest_period": max(tx_periods) if tx_periods else None})

    # Compare raw pages with DB.
    market_manifest = json.loads((WORK / "logs" / "manifest_fang_market.json").read_text(encoding="utf-8"))
    from crawl_fang_market import parse_report, period_to_iso
    raw_compared = 0
    raw_mismatch = []
    for scope, info in market_manifest.get("pages", {}).items():
        raw_path = ROOT / info["raw_path"]
        if not raw_path.exists():
            raw_mismatch.append({"scope": scope, "error": "raw missing"})
            continue
        rep = parse_report(read_gz(raw_path), is_city=(scope == "郑州市"))
        series = rep.get("series") or {}
        for x, y1, y2 in zip(series.get("x", []), series.get("y1", []), series.get("y2", [])):
            period = period_to_iso(str(x))
            if y1 is not None:
                raw_compared += 1
                if not close(trend_map.get((scope, period, "reference_price")), float(y1), 0.002):
                    raw_mismatch.append({"scope": scope, "period": period, "metric": "reference_price",
                                         "raw": y1, "db": trend_map.get((scope, period, "reference_price"))})
            if y2 is not None and float(y2) > 0:
                raw_compared += 1
                if not close(trend_map.get((scope, period, "published_transactions")), float(y2), 0.002):
                    raw_mismatch.append({"scope": scope, "period": period, "metric": "published_transactions",
                                         "raw": y2, "db": trend_map.get((scope, period, "published_transactions"))})
    report["raw_trends_compared"] = {"points": raw_compared, "mismatches": len(raw_mismatch),
                                     "examples": raw_mismatch[:5]}
    check("raw_market_pages_match_db",
          raw_compared == 685 and not raw_mismatch,
          report["raw_trends_compared"])

    # Reference MoM matches district summary.
    mom_errors = []
    for r in q("SELECT district_name,latest_reference_price,reference_mom_pct,reference_period,price_points FROM district_summary"):
        series = sorted((p, v) for p, v in ref_by_scope.get(r["district_name"], []))
        if not series:
            continue
        latest_p, latest_v = series[-1]
        prev_v = series[-2][1] if len(series) > 1 else None
        mom = round((latest_v / prev_v - 1) * 100, 2) if prev_v else None
        if (not close(r["latest_reference_price"], latest_v, 0.002)
                or not close(r["reference_mom_pct"], mom, 0.011)
                or r["reference_period"] != latest_p or r["price_points"] != len(series)):
            mom_errors.append({"district": r["district_name"], "summary": r,
                               "computed": {"latest": latest_v, "mom": mom, "period": latest_p, "n": len(series)}})
    check("district_reference_price_mom", not mom_errors, mom_errors[:3])
    report["district_reference_latest"] = q(
        "SELECT district_name,latest_reference_price,reference_mom_pct,reference_period FROM district_summary "
        "WHERE latest_reference_price IS NOT NULL ORDER BY district_name")

    # Freshness and access limitations.
    latest_capture = one("SELECT MAX(captured_at) FROM listings")
    latest_trend_capture = one("SELECT MAX(captured_at) FROM price_trends")
    src_type = q(
        "SELECT source,property_type,COUNT(*) n,MIN(captured_at) first_capture,MAX(captured_at) latest_capture "
        "FROM listings GROUP BY source,property_type ORDER BY source,property_type")
    report["freshness"] = {
        "latest_listing_captured_at": latest_capture,
        "latest_trend_captured_at": latest_trend_capture,
        "summary_captured_at": summary.get("captured_at"),
        "checked_at": report["checked_at"],
        "by_source_type": src_type,
    }
    check("latest_capture_2026_12_31", latest_capture == "2026-12-31T15:12:57+08:00", latest_capture)
    check("summary_latest_capture_matches", summary.get("latest_listing_captured_at") == latest_capture,
          summary.get("latest_listing_captured_at"))
    state_files = ["state_ke.json", "state_lianjia.json", "state_anjuke.json", "state_anjuke_partial.json"]
    report["login_state_files_present"] = {n: (WORK / "login" / n).exists() for n in state_files}
    check("login_states_absent", not any(report["login_state_files_present"].values()),
          report["login_state_files_present"])

    report["limitations"] = [
        "房源最新采集时间为 2026-12-31T15:12:57+08:00（安居客二手房）；房天下二手房/新房分别停在 2026-12-30、2026-12-31；本快照不是 2027-01-01 的新抓取。",
        "登录态 state 文件已清理；无法在不重新登录、不绕过验证码的前提下增量刷新四站。",
        "参考均价序列 2024-01…2026-12 共 396 点；其中 2026-12 抓取于 2026-12-30，为月末前月内读数，不是月末终值。",
        "成交量序列仅保留源页面 y2>0 的月份，共 289 行；2026-12 所有口径均无成交量，郑东新区/航空港区全缺；不是解析失败。",
        "房天下二手房为移动端默认排序快照（7,495 条），详情成功 7,276/7,495；房天下新房仅列表前 2 页 144 个、无详情；链家新房仅 30 个、登录过期；安居客 6 个叶子触及 3,000 条/50 页上限。",
        "13 条价格/面积/户型互相冲突的高价挂牌无法可靠判断是总价、单价还是面积录错，保留原值并标记 suspect，不纳入均价统计；未做无依据的大规模改价。",
        "158 条单价低于 1,000 元/㎡ 的二手房标记 low；原值保留，不纳入均价/中位数。",
        "13 条 suspect 与 158 条 low 合计 171 条不影响房源计数；它们被排除的只是均价/中位数/价格区间统计。",
        "房天下 104/144 个新房列表原始页未归档（含 2510148789、2510157385 两个本期修正项目的列表页；数据库仍保留其 price_text）；未重抓补齐。",
        "GeoServer 8600 未启动，未做 REST/WFS 在线复验；本地 shapefile 与 geoserver_data 副本已由修复后的库重新生成。",
    ]

    report["ok"] = not report["failures"]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    con.close()

    print("WROTE", OUT)
    print("CHECKS", len(checks), "FAILURES", report["failures"])
    print("COUNTS", json.dumps(counts, ensure_ascii=False))
    print("QUALITY", quality_counts)
    print("BUILDYEARS", json.dumps({k: dict(v) for k, v in by_type.items()}, ensure_ascii=False))
    print("STREET", json.dumps(report["street_examples"], ensure_ascii=False))
    print("LOCATION_MAX", report["location_max_stats"])
    print("TRENDS", report["price_trends"]["reference_rows"], "raw compared", report["raw_trends_compared"])
    if report["failures"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
