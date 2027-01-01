"""Build lightweight street/block price aggregates for zoom-aware maps.

The 368k-listing database is far too heavy to aggregate in the browser.  City
and district overviews therefore use this small precomputed layer (~400
points); individual housing locations are loaded only for the visible bbox at
street/community zoom.
"""
from __future__ import annotations

import json
import sqlite3
import sys
import time
from pathlib import Path

from data_quality import price_valid_sql

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "zz_property.sqlite3"
GEO = ROOT / "data" / "geo"


def build() -> tuple[int, int]:
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=30)
    con.row_factory = sqlite3.Row
    t0 = time.time()
    valid = price_valid_sql("l")
    sql = f"""
        SELECT COALESCE(NULLIF(l.district_name, ''), '未标注') AS district_name,
               COALESCE(NULLIF(l.business_area, ''), '未标注板块') AS business_area,
               COUNT(*) AS n,
               SUM(CASE WHEN {valid} THEN 1 ELSE 0 END) AS valid_n,
               SUM(CASE WHEN {valid} THEN l.unit_price_yuan_sqm ELSE 0 END) AS price_sum,
               AVG(CASE WHEN {valid} THEN l.unit_price_yuan_sqm END) AS avg_unit,
               MIN(CASE WHEN {valid} THEN l.unit_price_yuan_sqm END) AS min_unit,
               MAX(CASE WHEN {valid} THEN l.unit_price_yuan_sqm END) AS max_unit,
               AVG(p.lon) AS lon, AVG(p.lat) AS lat,
               SUM(CASE WHEN l.property_type = 'xinfang' THEN 1 ELSE 0 END) AS nx,
               SUM(CASE WHEN l.property_type = 'ershoufang' THEN 1 ELSE 0 END) AS ne,
               COUNT(DISTINCT l.source) AS sources,
               COUNT(DISTINCT NULLIF(l.community_name, '')) AS communities
        FROM listings l
        JOIN listing_points p ON p.source = l.source AND p.source_id = l.source_id
        WHERE p.lon IS NOT NULL AND p.lat IS NOT NULL
          AND l.unit_price_yuan_sqm IS NOT NULL
        GROUP BY 1, 2
    """
    rows = [dict(r) for r in con.execute(sql)]
    con.close()
    features = []
    centroids: dict[str, dict] = {}
    for r in rows:
        district = r["district_name"] or "未标注"
        area = r["business_area"] or "未标注板块"
        if area == "未标注板块":
            continue  # avoid drawing a fake "street" for listings without a business-area label
        key = f"{district}|{area}"
        props = {
            "street_key": "s:" + key,
            "name": area,
            "business_area": area,
            "district_name": district,
            "count": int(r["n"]),
            "valid_price_count": int(r["valid_n"] or 0),
            "avg_unit_price": round(float(r["avg_unit"]), 1) if r["avg_unit"] is not None else None,
            "min_unit_price": round(float(r["min_unit"]), 1) if r["min_unit"] is not None else None,
            "max_unit_price": round(float(r["max_unit"]), 1) if r["max_unit"] is not None else None,
            "n_xinfang": int(r["nx"] or 0),
            "n_ershoufang": int(r["ne"] or 0),
            "source_count": int(r["sources"] or 0),
            "community_count": int(r["communities"] or 0),
            "lon": round(float(r["lon"]), 7),
            "lat": round(float(r["lat"]), 7),
            "geo_level": "street",
        }
        features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [props["lon"], props["lat"]]}, "properties": props})
        centroids[key] = {"district_name": district, "business_area": area, "lon": props["lon"], "lat": props["lat"]}
    features.sort(key=lambda f: (-f["properties"]["count"], f["properties"]["street_key"]))
    GEO.mkdir(parents=True, exist_ok=True)
    (GEO / "zz_street_aggregates.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "name": "zz_street_aggregates", "features": features}, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    (GEO / "zz_street_centroids.json").write_text(
        json.dumps({"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "groups": centroids}, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    print(f"street aggregates: {len(features)} groups in {time.time()-t0:.1f}s")
    return len(features), len(centroids)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    build()
