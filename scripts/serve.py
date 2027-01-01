"""郑州房产地理信息系统 — 本地 Web 地图 + JSON API（FastAPI/Uvicorn）。"""
from __future__ import annotations

import argparse
import json
import math
import mimetypes
import re
import sqlite3
import time
from pathlib import Path
from typing import Any

import requests
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, ORJSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.requests import Request

from common import DATA, RAW, ROOT, URBAN_DISTRICTS
from data_quality import price_valid_sql

mimetypes.add_type("image/webp", ".webp")

DB = DATA / "zz_property.sqlite3"
WEB = DATA / "web"
app = FastAPI(title="郑州房产地理信息快照 API", version="1.0.0", default_response_class=ORJSONResponse)
app.add_middleware(GZipMiddleware, minimum_size=1200)


def conn() -> sqlite3.Connection:
    con = sqlite3.connect(DB, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA query_only=ON")
    return con


@app.middleware("http")
async def no_cache_api(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/api/geo/") and response.status_code == 200:
        # 静态地理底图/边界 GeoJSON：允许浏览器缓存，避免每次刷新重下几十 MB
        response.headers["Cache-Control"] = "public, max-age=1800"
    elif path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


def rows(con: sqlite3.Connection, sql: str, params: tuple | list = ()) -> list[dict]:
    return [dict(r) for r in con.execute(sql, params).fetchall()]


def one(con: sqlite3.Connection, sql: str, params: tuple | list = ()) -> dict | None:
    r = con.execute(sql, params).fetchone()
    return dict(r) if r else None


def parse_json_field(value: Any, default: Any) -> Any:
    try:
        return json.loads(value) if value else default
    except Exception:
        return default


APP_SOURCES = ["ke", "lianjia", "fang", "anjuke"]
SCOPE_TYPES = ("city", "district", "business", "street", "community", "location", "subway")
BUILDING_KIND_SQL = """CASE
        WHEN l.building_type LIKE '%别墅%' OR l.building_type LIKE '%联排%' OR l.building_type LIKE '%独栋%'
             OR l.building_type LIKE '%双拼%' OR l.building_type LIKE '%叠拼%' THEN 'villa'
        WHEN l.total_floors >= 12 THEN 'high'
        WHEN l.total_floors >= 8 THEN CASE WHEN l.building_type LIKE '%洋房%' OR l.building_type LIKE '%洋楼%' THEN 'garden' ELSE 'mid' END
        WHEN l.total_floors >= 4 THEN CASE WHEN l.building_type LIKE '%洋房%' OR l.building_type LIKE '%洋楼%' THEN 'garden' ELSE 'multi' END
        WHEN l.total_floors >= 1 THEN CASE WHEN l.building_type LIKE '%洋房%' OR l.building_type LIKE '%洋楼%' THEN 'garden' ELSE 'low' END
        WHEN l.building_type LIKE '%洋房%' OR l.building_type LIKE '%洋楼%' THEN 'garden'
        WHEN l.building_type LIKE '%小高层%' THEN 'mid'
        WHEN l.building_type LIKE '%高层%' THEN 'high'
        WHEN l.building_type LIKE '%多层%' THEN 'multi'
        WHEN l.building_type LIKE '%平房%' THEN 'low'
        WHEN l.building_type LIKE '%塔楼%' OR l.building_type LIKE '%板塔结合%' THEN 'high'
        ELSE 'residential'
    END"""
BUILDING_KIND_LABELS = {
    "villa": "别墅", "garden": "洋楼", "high": "高层", "mid": "小高层",
    "multi": "多层", "low": "低层", "residential": "住宅",
}
# Mode votes are encoded as count * 100 + priority; higher priority wins ties.
BUILDING_KIND_BY_CODE = {
    7: "villa", 6: "garden", 5: "high", 4: "mid", 3: "multi", 2: "low", 1: "residential",
}
_FILTERS_CACHE: dict[str, Any] = {"at": 0.0, "data": None}
_MAP_LOC_CACHE: dict[tuple, tuple[float, dict]] = {}
_MAP_STREET_CACHE: dict[tuple, tuple[float, dict]] = {}
_STREET_CENTROIDS: dict[str, dict] | None = None
_SEARCH_CACHE: dict[str, tuple[float, dict]] = {}
_SEARCH_STATIC: dict[str, Any] = {"at": 0.0, "data": None}


def _like_escape(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _search_static() -> dict[str, Any]:
    """Street, business-area and district lookup lists built once from street aggregates."""
    cached = _SEARCH_STATIC.get("data")
    if cached is not None and (time.time() - float(_SEARCH_STATIC.get("at") or 0.0)) < 3600:
        return cached
    path = DATA / "geo" / "zz_street_aggregates.geojson"
    try:
        feats = json.loads(path.read_text(encoding="utf-8")).get("features", [])
    except Exception:
        feats = []
    streets: list[dict] = []
    district_acc: dict[str, dict] = {}
    business_acc: dict[str, dict] = {}
    for f in feats:
        pr = f.get("properties") or {}
        lon, lat = pr.get("lon"), pr.get("lat")
        geom = f.get("geometry") or {}
        if (lon is None or lat is None) and geom.get("type") == "Point":
            coords = geom.get("coordinates") or [None, None]
            lon, lat = coords[0], coords[1]
        if lon is None or lat is None:
            continue
        name = str(pr.get("name") or "").strip()
        if not name:
            continue
        district = str(pr.get("district_name") or "").strip()
        business = str(pr.get("business_area") or name).strip()
        count = int(pr.get("count") or 0)
        valid_count = int(pr.get("valid_price_count") or count)
        avg = float(pr.get("avg_unit_price") or 0)
        streets.append({
            "street_key": pr.get("street_key") or f"s:{district}|{business}", "name": name,
            "district": district, "business_area": business, "count": count, "valid_price_count": valid_count,
            "avg_unit_price": avg, "lon": float(lon), "lat": float(lat),
        })
        for acc, key in ((district_acc, district), (business_acc, business)):
            if not key:
                continue
            g = acc.setdefault(key, {"name": key, "count": 0, "valid_price_count": 0, "lon_sum": 0.0, "lat_sum": 0.0, "price_sum": 0.0, "districts": {}})
            g["count"] += count
            g["valid_price_count"] += valid_count
            g["lon_sum"] += float(lon) * count
            g["lat_sum"] += float(lat) * count
            g["price_sum"] += avg * valid_count
            if district:
                g["districts"][district] = g["districts"].get(district, 0) + count

    def finish(acc: dict[str, dict]) -> list[dict]:
        out = []
        for g in acc.values():
            if not g["count"]:
                continue
            top_district = max(g["districts"].items(), key=lambda kv: kv[1])[0] if g["districts"] else ""
            out.append({
                "name": g["name"], "district": top_district, "count": g["count"],
                "valid_price_count": g["valid_price_count"],
                "lon": round(g["lon_sum"] / g["count"], 7), "lat": round(g["lat_sum"] / g["count"], 7),
                "avg_unit_price": round(g["price_sum"] / g["valid_price_count"], 1) if g["valid_price_count"] else None,
            })
        return out

    data = {"streets": streets, "districts": finish(district_acc), "businesses": finish(business_acc)}
    _SEARCH_STATIC["at"] = time.time()
    _SEARCH_STATIC["data"] = data
    return data


def _apply_common_filters(
    where: list[str], params: list[Any], *, source: str = "", district: str = "",
    property_type: str = "", layout: str = "", rooms: int | None = None,
    orientation: str = "", decoration: str = "", building_type: str = "",
    floor_level: str = "", build_year_min: int | None = None, build_year_max: int | None = None,
    house_age_min: int | None = None, house_age_max: int | None = None,
    total_floors_min: int | None = None, total_floors_max: int | None = None,
    area_min: float | None = None, area_max: float | None = None,
    unit_price_min: float | None = None, unit_price_max: float | None = None,
    total_price_min: float | None = None, total_price_max: float | None = None,
    follow_min: int | None = None, status: str = "",
    business_area: str = "", subway_station: str = "", floor_exact: int | None = None,
) -> None:
    """Shared listing filters (table alias `l`) used by both the H5 API and the map APIs.

    Price semantics: unit_price_* = 元/㎡ (新房为参考均价); total_price_* = 总价 万元
    (新房为起价/总价下限).  `status` (在售/待售/售罄) only applies to new-house projects.
    """
    if source:
        where.append("l.source = ?")
        params.append(source)
    if district:
        where.append("l.district_name = ?")
        params.append(district)
    if property_type in ("ershoufang", "xinfang"):
        where.append("l.property_type = ?")
        params.append(property_type)
    if layout:
        where.append("l.layout LIKE ?")
        params.append(f"%{layout}%")
    if rooms:
        if rooms >= 5:
            where.append("(l.bedrooms >= 5 OR l.layout LIKE '%5室%' OR l.layout LIKE '%6室%' OR l.layout LIKE '%7室%' OR l.layout LIKE '%8室%')")
        else:
            where.append("(l.bedrooms = ? OR l.layout LIKE ?)")
            params.extend([rooms, f"%{rooms}室%"])
    if orientation:
        where.append("l.orientation LIKE ?")
        params.append(f"%{orientation}%")
    if decoration:
        where.append("l.decoration LIKE ?")
        params.append(f"%{decoration}%")
    if building_type:
        where.append("l.building_type LIKE ?")
        params.append(f"%{building_type}%")
    if floor_level:
        where.append("l.floor_desc LIKE ?")
        params.append(f"{floor_level}%")
    if build_year_min is not None:
        where.append("l.build_year >= ?")
        params.append(build_year_min)
    if build_year_max is not None:
        where.append("l.build_year <= ?")
        params.append(build_year_max)
    if house_age_min is not None:
        where.append("l.house_age >= ?")
        params.append(house_age_min)
    if house_age_max is not None:
        where.append("l.house_age <= ?")
        params.append(house_age_max)
    if total_floors_min is not None:
        where.append("l.total_floors >= ?")
        params.append(total_floors_min)
    if total_floors_max is not None:
        where.append("l.total_floors <= ?")
        params.append(total_floors_max)
    if area_min is not None:
        where.append("l.area_sqm >= ?")
        params.append(area_min)
    if area_max is not None:
        where.append("l.area_sqm <= ?")
        params.append(area_max)
    if unit_price_min is not None:
        where.append("l.unit_price_yuan_sqm >= ?")
        params.append(unit_price_min)
    if unit_price_max is not None:
        where.append("l.unit_price_yuan_sqm <= ?")
        params.append(unit_price_max)
    if total_price_min is not None:
        where.append("l.total_price_wan >= ?")
        params.append(total_price_min)
    if total_price_max is not None:
        where.append("l.total_price_wan <= ?")
        params.append(total_price_max)
    if follow_min is not None:
        where.append("l.follow_count >= ?")
        params.append(follow_min)
    if status:
        where.append("json_extract(l.extra_json, '$.status') = ?")
        params.append(status)
    if floor_exact is not None:
        where.append("l.floor_desc = ? COLLATE NOCASE")
        params.append(f"{floor_exact}层")
    if business_area:
        where.append("l.business_area = ?")
        params.append(business_area)
    if subway_station:
        where.append("EXISTS (SELECT 1 FROM listing_subway s WHERE s.source=l.source AND s.source_id=l.source_id AND s.station=?)")
        params.append(subway_station)


def _map_filters(
    source: str = "", district: str = "", price_min: float | None = None, price_max: float | None = None,
    rooms: str = "", property_type: str = "", orientation: str = "", decoration: str = "",
    building_type: str = "", floor_level: str = "", build_year_min: int | None = None,
    build_year_max: int | None = None, house_age_min: int | None = None, house_age_max: int | None = None,
    total_floors_min: int | None = None, total_floors_max: int | None = None,
    area_min: float | None = None, area_max: float | None = None,
    total_price_min: float | None = None, total_price_max: float | None = None,
    follow_min: int | None = None, status: str = "",
    business_area: str = "", subway_station: str = "", floor_exact: int | None = None,
) -> tuple[list[str], list[Any]]:
    """Shared filters for location aggregation + per-location listing list (map.html popups).

    price_min/price_max keep their map meaning: 单价 元/㎡.  total_price_* = 总价 万元.
    """
    where = ["p.lon IS NOT NULL", "p.location_key IS NOT NULL"]
    params: list[Any] = []
    room_int = int(rooms) if rooms and str(rooms).isdigit() else None
    _apply_common_filters(
        where, params, source=source, district=district, property_type=property_type, rooms=room_int,
        orientation=orientation, decoration=decoration, building_type=building_type, floor_level=floor_level,
        build_year_min=build_year_min, build_year_max=build_year_max, house_age_min=house_age_min,
        house_age_max=house_age_max, total_floors_min=total_floors_min, total_floors_max=total_floors_max,
        area_min=area_min, area_max=area_max, unit_price_min=price_min, unit_price_max=price_max,
        total_price_min=total_price_min, total_price_max=total_price_max, follow_min=follow_min, status=status,
        business_area=business_area, subway_station=subway_station, floor_exact=floor_exact,
    )
    return where, params


def _apply_scope_filter(where: list[str], params: list[Any], scope_type: str, scope_key: str) -> None:
    """Apply GET /api/listings scope_type/scope_key as parameterised conditions.

    No scope at all leaves the query untouched.  ``city`` ignores scope_key; every
    other scope requires a non-empty key.  ``street`` keys are ``s:<district>|<business>``.
    """
    st = (scope_type or "").strip()
    key = (scope_key or "").strip()
    if not st:
        if key:
            raise HTTPException(400, "scope_key requires scope_type")
        return
    if st not in SCOPE_TYPES:
        raise HTTPException(400, "invalid scope_type; expected one of: " + ", ".join(SCOPE_TYPES))
    if st == "city":
        return
    if not key:
        raise HTTPException(400, f"scope_key is required for scope_type={st}")
    if st == "district":
        where.append("l.district_name = ?")
        params.append(key)
    elif st == "business":
        where.append("l.business_area = ?")
        params.append(key)
    elif st == "street":
        if not key.startswith("s:"):
            raise HTTPException(400, "street scope_key must be s:<district>|<business_area>")
        parts = key[2:].split("|")
        if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
            raise HTTPException(400, "street scope_key must be s:<district>|<business_area>")
        where.append("l.district_name = ?")
        params.append(parts[0].strip())
        where.append("l.business_area = ?")
        params.append(parts[1].strip())
    elif st == "community":
        where.append("p.community_key = ?")
        params.append(key)
    elif st == "location":
        where.append("p.location_key = ?")
        params.append(key)
    elif st == "subway":
        where.append(
            "EXISTS (SELECT 1 FROM listing_subway scope_s WHERE scope_s.source=l.source "
            "AND scope_s.source_id=l.source_id AND scope_s.station=?)"
        )
        params.append(key)


@app.get("/api/health")
def health():
    if not DB.exists():
        raise HTTPException(503, "database not built")
    con = conn()
    n = con.execute("SELECT COUNT(*) FROM listings").fetchone()[0]
    con.close()
    return {"ok": True, "listings": n}


@app.get("/api/summary")
def summary():
    p = DATA / "zz_summary.json"
    data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    data["geoserver"] = {
        "url": "http://127.0.0.1:8600/geoserver",
        "workspace": "zz",
        "wfs": "http://127.0.0.1:8600/geoserver/zz/ows?service=WFS&version=1.1.0&request=GetFeature&typeName=zz:zz_districts&outputFormat=application/json",
    }
    data["app"] = {"name": "郑州房产地理信息快照", "mode": "live-api"}
    return data


@app.get("/api/districts")
def districts():
    con = conn()
    data = rows(con, "SELECT * FROM district_summary")
    order = {d["name"]: i for i, d in enumerate(URBAN_DISTRICTS)}
    data.sort(key=lambda x: (0 if x["district_name"] in order else 1, order.get(x["district_name"], 999), -x["listing_count"]))
    for d in data:
        d["sources"] = parse_json_field(d.get("sources_json"), {})
    con.close()
    return {"items": data}


@app.get("/api/filters")
def filters():
    """Available filter facets for the H5 and map UIs (counts + value ranges)."""
    cached = _FILTERS_CACHE.get("data")
    if cached is not None and (time.time() - _FILTERS_CACHE.get("at", 0.0)) < 300:
        return cached
    con = conn()

    def grouped(sql: str, key: str = "value", label: str | None = None) -> list[dict]:
        out = []
        for r in rows(con, sql):
            d = {key: r.get("value"), "count": r.get("n")}
            if label:
                d[label] = r.get("label") or r.get("value")
            out.append(d)
        return out

    def range_block(where: str = "", with_follow: bool = True) -> dict:
        # One scan for all numeric ranges instead of ~17 separate MIN/MAX scans.
        sql = f"""SELECT MIN(build_year) build_year_min, MAX(build_year) build_year_max,
                         MIN(house_age) house_age_min, MAX(house_age) house_age_max,
                         MIN(total_floors) total_floors_min, MAX(total_floors) total_floors_max,
                         MIN(area_sqm) area_sqm_min, MAX(area_sqm) area_sqm_max,
                         MIN(CASE WHEN {price_valid_sql()} THEN unit_price_yuan_sqm END) unit_price_min,
                         MAX(CASE WHEN {price_valid_sql()} THEN unit_price_yuan_sqm END) unit_price_max,
                         MIN(CASE WHEN total_price_wan BETWEEN 5 AND 50000 THEN total_price_wan END) total_price_min,
                         MAX(CASE WHEN total_price_wan BETWEEN 5 AND 50000 THEN total_price_wan END) total_price_max,
                         MIN(follow_count) follow_count_min, MAX(follow_count) follow_count_max
                  FROM listings WHERE 1=1 {where}"""
        r = one(con, sql) or {}
        out = {}
        for key in ["build_year", "house_age", "total_floors", "area_sqm", "unit_price", "total_price"]:
            out[key] = {"min": r.get(key + "_min"), "max": r.get(key + "_max")}
        if with_follow:
            out["follow_count"] = {"min": r.get("follow_count_min"), "max": r.get("follow_count_max")}
        return out

    out: dict[str, Any] = {}
    out["property_types"] = grouped("SELECT property_type value, COUNT(*) n FROM listings GROUP BY property_type")
    out["sources"] = grouped("SELECT source value, COUNT(*) n FROM listings GROUP BY source ORDER BY n DESC")
    out["sources_by_type"] = rows(
        con, "SELECT source, property_type, COUNT(*) n FROM listings GROUP BY source, property_type ORDER BY source"
    )
    out["districts"] = grouped(
        "SELECT district_name value, COUNT(*) n FROM listings WHERE district_name IS NOT NULL AND district_name != '' GROUP BY district_name ORDER BY n DESC"
    )
    out["business_areas"] = grouped(
        "SELECT business_area value, COUNT(*) n FROM listings WHERE business_area IS NOT NULL AND business_area != '' GROUP BY business_area ORDER BY n DESC"
    )
    out["subway_stations"] = grouped(
        "SELECT station value, COUNT(*) n FROM listing_subway GROUP BY station ORDER BY n DESC"
    )
    out["floor_numbers"] = grouped(
        "SELECT CAST(REPLACE(floor_desc,'层','') AS INTEGER) value, COUNT(*) n FROM listings "
        "WHERE floor_desc GLOB '[0-9]*层' AND floor_desc NOT LIKE '%共%' AND floor_desc NOT LIKE '%/%' GROUP BY 1 ORDER BY 1"
    )
    out["orientations"] = grouped(
        "SELECT orientation value, COUNT(*) n FROM listings WHERE orientation IS NOT NULL AND orientation != '' GROUP BY orientation ORDER BY n DESC LIMIT 40"
    )
    out["decorations"] = grouped(
        "SELECT decoration value, COUNT(*) n FROM listings WHERE decoration IS NOT NULL AND decoration != '' GROUP BY decoration ORDER BY n DESC LIMIT 20"
    )
    out["building_types"] = grouped(
        "SELECT building_type value, COUNT(*) n FROM listings WHERE building_type IS NOT NULL AND building_type != '' GROUP BY building_type ORDER BY n DESC LIMIT 30"
    )
    out["xinfang_status"] = grouped(
        "SELECT json_extract(extra_json,'$.status') value, COUNT(*) n FROM listings WHERE property_type='xinfang' AND json_extract(extra_json,'$.status') IS NOT NULL GROUP BY value ORDER BY n DESC"
    )
    out["floor_levels"] = [
        {"value": "低", "label": "低楼层"}, {"value": "中", "label": "中楼层"}, {"value": "高", "label": "高楼层"},
    ]
    out["room_options"] = [
        {"value": 1, "label": "一室"}, {"value": 2, "label": "二室"}, {"value": 3, "label": "三室"},
        {"value": 4, "label": "四室"}, {"value": 5, "label": "五室及以上"},
    ]
    out["ranges"] = range_block()
    out["ranges_by_type"] = {
        pt: range_block(f"AND property_type='{pt}'", with_follow=False)
        for pt in ("ershoufang", "xinfang")
    }
    con.close()
    _FILTERS_CACHE["at"] = time.time()
    _FILTERS_CACHE["data"] = out
    return out


@app.get("/api/listings")
def listings(
    q: str = "", source: str = "", district: str = "", layout: str = "",
    rooms: int | None = None, price_min: float | None = None, price_max: float | None = None,
    total_price_min: float | None = None, total_price_max: float | None = None,
    unit_price_min: float | None = None, unit_price_max: float | None = None,
    area_min: float | None = None, area_max: float | None = None,
    property_type: str = "", orientation: str = "", decoration: str = "", building_type: str = "",
    floor_level: str = "", build_year_min: int | None = None, build_year_max: int | None = None,
    house_age_min: int | None = None, house_age_max: int | None = None,
    total_floors_min: int | None = None, total_floors_max: int | None = None,
    follow_min: int | None = None, status: str = "",
    business_area: str = "", subway_station: str = "", floor_exact: int | None = None,
    has_coords: int = 0, scope_type: str = "", scope_key: str = "",
    sort: str = "unit_desc", page: int = Query(1, ge=1),
    page_size: int = Query(24, ge=1, le=100),
):
    where: list[str] = []
    params: list[Any] = []
    joins = "LEFT JOIN listing_points p ON p.source=l.source AND p.source_id=l.source_id"
    _apply_scope_filter(where, params, scope_type, scope_key)
    con = conn()
    if q:
        # Every whitespace-separated term must match (AND).  Short terms use
        # LIKE; terms of >=3 characters can use the trigram FTS index.
        for term in q.strip().split():
            if len(term) >= 3:
                safe = '"' + term.replace('"', '""') + '"'
                sub = "SELECT source || '|' || source_id FROM listings_fts WHERE listings_fts MATCH ?"
                where.append(f"(l.source || '|' || l.source_id IN ({sub}) OR l.source_id = ?)")
                params.extend([safe, term])
            else:
                like = f"%{term}%"
                where.append("(l.title LIKE ? OR l.community_name LIKE ? OR l.district_name LIKE ? OR l.business_area LIKE ? OR l.layout LIKE ? OR l.source_id = ?)")
                params.extend([like] * 5 + [term])
    _apply_common_filters(
        where, params, source=source, district=district, property_type=property_type, layout=layout,
        rooms=rooms, orientation=orientation, decoration=decoration, building_type=building_type,
        floor_level=floor_level, build_year_min=build_year_min, build_year_max=build_year_max,
        house_age_min=house_age_min, house_age_max=house_age_max, total_floors_min=total_floors_min,
        total_floors_max=total_floors_max, area_min=area_min, area_max=area_max,
        unit_price_min=unit_price_min, unit_price_max=unit_price_max,
        total_price_min=(total_price_min if total_price_min is not None else price_min),
        total_price_max=(total_price_max if total_price_max is not None else price_max),
        follow_min=follow_min, status=status,
        business_area=business_area, subway_station=subway_station, floor_exact=floor_exact,
    )
    if has_coords:
        where.append("p.lon IS NOT NULL")
    wsql = (" WHERE " + " AND ".join(where)) if where else ""
    sort_map = {
        "unit_desc": "l.unit_price_yuan_sqm IS NULL, l.unit_price_yuan_sqm DESC, l.rowid",
        "unit_asc": "l.unit_price_yuan_sqm IS NULL, l.unit_price_yuan_sqm ASC, l.rowid",
        "total_desc": "l.total_price_wan IS NULL, l.total_price_wan DESC, l.rowid",
        "total_asc": "l.total_price_wan IS NULL, l.total_price_wan ASC, l.rowid",
        "area_desc": "l.area_sqm IS NULL, l.area_sqm DESC, l.rowid",
        "area_asc": "l.area_sqm IS NULL, l.area_sqm ASC, l.rowid",
        "build_year_desc": "l.build_year IS NULL, l.build_year DESC, l.rowid",
        "build_year_asc": "l.build_year IS NULL, l.build_year ASC, l.rowid",
        "house_age_asc": "l.house_age IS NULL, l.house_age ASC, l.rowid",
        "house_age_desc": "l.house_age IS NULL, l.house_age DESC, l.rowid",
        "follow_desc": "l.follow_count IS NULL, l.follow_count DESC, l.rowid",
        "recent": "l.captured_at DESC, l.rowid",
    }
    order = sort_map.get(sort, sort_map["unit_desc"])
    total = con.execute(f"SELECT COUNT(*) FROM listings l {joins}{wsql}", params).fetchone()[0]
    # Return EVERY listing field (all columns) plus the matched map location and Fang detail extras.
    sql = f"""SELECT l.*, p.lon,p.lat,p.coord_precision,p.coord_origin,p.location_key,p.geo_level,
                     p.building_name,p.match_method,
                     d.address AS fang_address,d.publish_date AS fang_publish_date,
                     d.business_avg_price,d.business_mom_pct,d.raw_path AS fang_detail_raw
              FROM listings l {joins}
              LEFT JOIN fang_details d ON d.source_id=l.source_id AND l.source='fang'
              {wsql} ORDER BY {order} LIMIT ? OFFSET ?"""
    data = rows(con, sql, [*params, page_size, (page - 1) * page_size])
    for r in data:
        r["tags"] = parse_json_field(r.pop("tags_json", None), [])
        r["extra"] = parse_json_field(r.pop("extra_json", None), {})
        r["property_type"] = r.get("property_type") or "ershoufang"
    con.close()
    return {"items": data, "total": total, "page": page, "page_size": page_size, "pages": math.ceil(total / page_size) if total else 0}


@app.get("/api/communities")
def communities(
    q: str = "", district: str = "", source: str = "", has_coords: int = 0,
    sort: str = "listings_desc", page: int = Query(1, ge=1), page_size: int = Query(24, ge=1, le=100),
):
    con = conn()
    where: list[str] = []
    params: list[Any] = []
    if q:
        like = f"%{q.strip()}%"
        where.append("(display_name LIKE ? OR district_name LIKE ?)")
        params.extend([like, like])
    if district:
        where.append("district_name = ?")
        params.append(district)
    if has_coords:
        where.append("lon IS NOT NULL")
    if source:
        where.append("source_counts LIKE ?")
        params.append(f'%"{source}"%')
    wsql = (" WHERE " + " AND ".join(where)) if where else ""
    sorts = {
        "listings_desc": "listing_count DESC, listing_count",
        "price_desc": "avg_unit_price IS NULL, avg_unit_price DESC",
        "price_asc": "avg_unit_price IS NULL, avg_unit_price ASC",
        "name": "display_name",
    }
    order = sorts.get(sort, sorts["listings_desc"])
    total = con.execute(f"SELECT COUNT(*) FROM community_summary{wsql}", params).fetchone()[0]
    data = rows(con, f"SELECT * FROM community_summary{wsql} ORDER BY {order} LIMIT ? OFFSET ?",
                [*params, page_size, (page - 1) * page_size])
    for r in data:
        r["source_counts"] = parse_json_field(r.pop("source_counts", None), {})
        r["top_layouts"] = parse_json_field(r.pop("top_layouts", None), [])
        r["top_tags"] = parse_json_field(r.pop("top_tags", None), [])
        r["top_orientations"] = parse_json_field(r.pop("top_orientations", None), [])
    con.close()
    return {"items": data, "total": total, "page": page, "page_size": page_size, "pages": math.ceil(total / page_size) if total else 0}


@app.get("/api/map/points")
def map_points(
    source: str = "", district: str = "", price_min: float | None = None, price_max: float | None = None,
    limit: int = Query(5000, ge=1, le=15000),
):
    con = conn()
    where = ["p.lon IS NOT NULL"]
    params: list[Any] = []
    if source:
        where.append("l.source = ?")
        params.append(source)
    if district:
        where.append("l.district_name = ?")
        params.append(district)
    if price_min is not None:
        where.append("l.unit_price_yuan_sqm >= ?")
        params.append(price_min)
    if price_max is not None:
        where.append("l.unit_price_yuan_sqm <= ?")
        params.append(price_max)
    data = rows(
        con,
        f"""SELECT l.source,l.source_id,l.title,l.community_name,l.district_name,l.business_area,
                   l.total_price_wan,l.unit_price_yuan_sqm,l.layout,l.area_sqm,l.tags_json,
                   l.orientation,l.decoration,l.build_year,p.lon,p.lat,p.coord_precision,p.coord_origin
            FROM listing_points p JOIN listings l ON l.source=p.source AND l.source_id=p.source_id
            WHERE {' AND '.join(where)} LIMIT ?""",
        [*params, limit],
    )
    for r in data:
        r["tags"] = parse_json_field(r.pop("tags_json", None), [])
        r["source_id"] = r["source_id"]
    total = con.execute("SELECT COUNT(*) FROM listing_points WHERE lon IS NOT NULL").fetchone()[0]
    con.close()
    return {"items": data, "total_geocoded": total, "returned": len(data), "crs": "EPSG:4326"}


@app.get("/api/map/locations")
def map_locations(
    source: str = "", district: str = "", price_min: float | None = None, price_max: float | None = None,
    rooms: str = "", property_type: str = "", orientation: str = "", decoration: str = "",
    building_type: str = "", floor_level: str = "", build_year_min: int | None = None,
    build_year_max: int | None = None, house_age_min: int | None = None, house_age_max: int | None = None,
    total_floors_min: int | None = None, total_floors_max: int | None = None,
    area_min: float | None = None, area_max: float | None = None,
    total_price_min: float | None = None, total_price_max: float | None = None,
    follow_min: int | None = None, status: str = "",
    business_area: str = "", subway_station: str = "", floor_exact: int | None = None,
    bbox: str = "",
    limit: int = Query(40000, ge=1, le=60000),
):
    """Aggregated map locations: every listing belongs to one location (building / community / area / district)."""
    _key = (source, district, price_min, price_max, rooms, property_type, orientation, decoration, building_type,
            floor_level, build_year_min, build_year_max, house_age_min, house_age_max, total_floors_min,
            total_floors_max, area_min, area_max, total_price_min, total_price_max, follow_min, status,
            business_area, subway_station, floor_exact, bbox, limit)
    _hit = _MAP_LOC_CACHE.get(_key)
    if _hit is not None and (time.time() - _hit[0]) < 180:
        return _hit[1]
    con = conn()
    where, params = _map_filters(
        source, district, price_min, price_max, rooms, property_type=property_type, orientation=orientation,
        decoration=decoration, building_type=building_type, floor_level=floor_level,
        build_year_min=build_year_min, build_year_max=build_year_max, house_age_min=house_age_min,
        house_age_max=house_age_max, total_floors_min=total_floors_min, total_floors_max=total_floors_max,
        area_min=area_min, area_max=area_max, total_price_min=total_price_min,
        total_price_max=total_price_max, follow_min=follow_min, status=status,
        business_area=business_area, subway_station="", floor_exact=floor_exact,
    )
    subway_join = ""
    if subway_station:
        # Driving the query from listing_subway is ~50x faster than a correlated
        # EXISTS check for a popular station.
        subway_join = " JOIN listing_subway s ON s.source=p.source AND s.source_id=p.source_id"
        where.append("s.station = ?")
        params.append(subway_station)
    if bbox:
        try:
            b = [float(x) for x in bbox.split(",")]
            if len(b) == 4:
                where.extend(["p.lon >= ?", "p.lon <= ?", "p.lat >= ?", "p.lat <= ?"])
                params.extend([b[0], b[2], b[1], b[3]])
        except ValueError:
            raise HTTPException(400, "bbox must be minLon,minLat,maxLon,maxLat")
    wsql = " AND ".join(where)
    data = rows(
        con,
        f"""WITH classified AS (
                SELECT p.location_key, p.lon, p.lat, p.geo_level, p.coord_precision, p.match_method,
                       p.community_key, p.community_name, p.building_name, p.district_name,
                       l.business_area, l.source, l.source_id, l.title, l.unit_price_yuan_sqm,
                       l.property_type, l.total_floors, l.building_type, l.price_quality,
                       {BUILDING_KIND_SQL} AS kind,
                       COUNT(*) OVER (PARTITION BY p.location_key, {BUILDING_KIND_SQL}) AS kind_n,
                       COUNT(*) OVER (PARTITION BY p.location_key, NULLIF(l.building_type, '')) AS bt_n
                FROM listing_points p{subway_join} JOIN listings l ON l.source=p.source AND l.source_id=p.source_id
                WHERE {wsql}
            )
            SELECT x.location_key, MAX(x.lon) lon, MAX(x.lat) lat, COUNT(*) count,
                   SUM(CASE WHEN {price_valid_sql('x')} THEN 1 ELSE 0 END) valid_price_count,
                   AVG(CASE WHEN {price_valid_sql('x')} THEN x.unit_price_yuan_sqm END) avg_unit_price,
                   MIN(CASE WHEN {price_valid_sql('x')} THEN x.unit_price_yuan_sqm END) min_unit_price,
                   MAX(CASE WHEN {price_valid_sql('x')} THEN x.unit_price_yuan_sqm END) max_unit_price,
                   MAX(x.geo_level) geo_level, MAX(x.coord_precision) coord_precision, MAX(x.match_method) match_method,
                   MAX(x.community_key) community_key,
                   CASE WHEN MAX(x.geo_level) IN ('business_area','district') THEN NULL ELSE MAX(x.community_name) END AS community_name,
                   MAX(x.building_name) building_name, MAX(x.district_name) district_name, MAX(x.business_area) business_area,
                   COUNT(DISTINCT x.source) source_count, MIN(x.source) sample_source,
                   SUM(CASE WHEN x.property_type='xinfang' THEN 1 ELSE 0 END) n_xinfang,
                   SUM(CASE WHEN x.property_type='ershoufang' THEN 1 ELSE 0 END) n_ershoufang,
                   MIN(x.source_id) sample_source_id, MIN(x.title) sample_title,
                   AVG(x.total_floors) avg_total_floors,
                   MAX(x.kind_n * 100 + CASE x.kind WHEN 'villa' THEN 7 WHEN 'garden' THEN 6 WHEN 'high' THEN 5
                                                     WHEN 'mid' THEN 4 WHEN 'multi' THEN 3 WHEN 'low' THEN 2 ELSE 1 END) mode_score,
                   MAX(CASE WHEN x.building_type IS NOT NULL AND x.building_type <> ''
                            THEN printf('%08d|', x.bt_n) || x.building_type END) bt_mode
            FROM classified x
            GROUP BY x.location_key ORDER BY count DESC, x.location_key LIMIT ?""",
        [*params, limit],
    )
    for r in data:
        if r.get("avg_unit_price") is not None:
            r["avg_unit_price"] = round(r["avg_unit_price"], 1)
        if r.get("valid_price_count") is not None:
            r["valid_price_count"] = int(r["valid_price_count"])
        # building_kind = mode of per-listing kinds; ties prefer villa > garden > high > mid > multi > low > residential.
        score = r.pop("mode_score", None)
        code = int(score) % 100 if score is not None else 0
        kind = BUILDING_KIND_BY_CODE.get(code, "residential")
        r["building_kind"] = kind
        r["building_kind_label"] = BUILDING_KIND_LABELS[kind]
        # building_type = most frequent non-empty raw building_type at this location
        # (ties keep the lexicographically larger value via MAX over padded count).
        bt_mode = r.pop("bt_mode", None)
        r["building_type"] = bt_mode.split("|", 1)[1] if isinstance(bt_mode, str) else None
        if r.get("avg_total_floors") is not None:
            r["avg_total_floors"] = round(r["avg_total_floors"], 1)
    tot = con.execute(
        f"""SELECT COUNT(DISTINCT p.location_key) locations, COUNT(*) listings
            FROM listing_points p{subway_join} JOIN listings l ON l.source=p.source AND l.source_id=p.source_id WHERE {wsql}""",
        params,
    ).fetchone()
    con.close()
    _resp = {
        "items": data, "total_locations": tot["locations"], "total_listings": tot["listings"],
        "returned": len(data), "crs": "EPSG:4326",
    }
    if len(_MAP_LOC_CACHE) > 24:
        _MAP_LOC_CACHE.clear()
    _MAP_LOC_CACHE[_key] = (time.time(), _resp)
    return _resp


@app.get("/api/map/streets")
def map_streets(
    source: str = "", district: str = "", price_min: float | None = None, price_max: float | None = None,
    rooms: str = "", property_type: str = "", orientation: str = "", decoration: str = "",
    building_type: str = "", floor_level: str = "", build_year_min: int | None = None,
    build_year_max: int | None = None, house_age_min: int | None = None, house_age_max: int | None = None,
    total_floors_min: int | None = None, total_floors_max: int | None = None,
    area_min: float | None = None, area_max: float | None = None,
    total_price_min: float | None = None, total_price_max: float | None = None,
    follow_min: int | None = None, status: str = "",
    business_area: str = "", subway_station: str = "", floor_exact: int | None = None,
):
    """Street/block average price bubbles for overview zooms (no listing points).

    Aggregates listings only (fast, no geometry join) and attaches precomputed
    street centroids from data/geo/zz_street_centroids.json.  Filter-aware.
    """
    global _STREET_CENTROIDS
    _key = (source, district, price_min, price_max, rooms, property_type, orientation, decoration, building_type,
            floor_level, build_year_min, build_year_max, house_age_min, house_age_max, total_floors_min,
            total_floors_max, area_min, area_max, total_price_min, total_price_max, follow_min, status,
            business_area, subway_station, floor_exact)
    _hit = _MAP_STREET_CACHE.get(_key)
    if _hit is not None and (time.time() - _hit[0]) < 180:
        return _hit[1]
    if _STREET_CENTROIDS is None:
        p = DATA / "geo" / "zz_street_centroids.json"
        _STREET_CENTROIDS = json.loads(p.read_text(encoding="utf-8")).get("groups", {}) if p.exists() else {}
    where = ["l.unit_price_yuan_sqm IS NOT NULL"]
    params: list[Any] = []
    rooms_int = int(rooms) if rooms and str(rooms).isdigit() else None
    _apply_common_filters(
        where, params, source=source, district=district, property_type=property_type, rooms=rooms_int,
        orientation=orientation, decoration=decoration, building_type=building_type, floor_level=floor_level,
        build_year_min=build_year_min, build_year_max=build_year_max, house_age_min=house_age_min,
        house_age_max=house_age_max, total_floors_min=total_floors_min, total_floors_max=total_floors_max,
        area_min=area_min, area_max=area_max, unit_price_min=price_min, unit_price_max=price_max,
        total_price_min=total_price_min, total_price_max=total_price_max, follow_min=follow_min, status=status,
        business_area=business_area, subway_station="", floor_exact=floor_exact,
    )
    subway_join = ""
    if subway_station:
        subway_join = " JOIN listing_subway s ON s.source=l.source AND s.source_id=l.source_id"
        where.append("s.station = ?")
        params.append(subway_station)
    con = conn()
    valid = price_valid_sql("l")
    rows_raw = rows(
        con,
        f"""SELECT COALESCE(NULLIF(l.district_name, ''), '未标注') AS district_name,
                   COALESCE(NULLIF(l.business_area, ''), '未标注板块') AS business_area,
                   COUNT(*) AS count,
                   SUM(CASE WHEN {valid} THEN 1 ELSE 0 END) AS valid_price_count,
                   SUM(CASE WHEN {valid} THEN l.unit_price_yuan_sqm ELSE 0 END) AS price_sum,
                   AVG(CASE WHEN {valid} THEN l.unit_price_yuan_sqm END) AS avg_unit_price,
                   MIN(CASE WHEN {valid} THEN l.unit_price_yuan_sqm END) AS min_unit_price,
                   MAX(CASE WHEN {valid} THEN l.unit_price_yuan_sqm END) AS max_unit_price,
                   SUM(CASE WHEN l.property_type='xinfang' THEN 1 ELSE 0 END) AS n_xinfang,
                   SUM(CASE WHEN l.property_type='ershoufang' THEN 1 ELSE 0 END) AS n_ershoufang,
                   COUNT(DISTINCT l.source) AS source_count,
                   COUNT(DISTINCT NULLIF(l.community_name, '')) AS community_count
            FROM listings l{subway_join} WHERE {' AND '.join(where)} GROUP BY 1, 2""",
        params,
    )
    # Headline count includes the handful of records without a numeric unit
    # price so it reconciles with the global summary (368,427).
    where_all = ["1=1"]
    params_all: list[Any] = []
    _apply_common_filters(
        where_all, params_all, source=source, district=district, property_type=property_type, rooms=rooms_int,
        orientation=orientation, decoration=decoration, building_type=building_type, floor_level=floor_level,
        build_year_min=build_year_min, build_year_max=build_year_max, house_age_min=house_age_min,
        house_age_max=house_age_max, total_floors_min=total_floors_min, total_floors_max=total_floors_max,
        area_min=area_min, area_max=area_max, unit_price_min=price_min, unit_price_max=price_max,
        total_price_min=total_price_min, total_price_max=total_price_max, follow_min=follow_min, status=status,
        business_area=business_area, subway_station="", floor_exact=floor_exact,
    )
    if subway_station:
        where_all.append("s.station = ?")
        params_all.append(subway_station)
    total_all = con.execute(
        f"SELECT COUNT(*) FROM listings l{subway_join} WHERE {' AND '.join(where_all)}", params_all
    ).fetchone()[0]
    con.close()
    streets = []
    dgroups: dict[str, dict] = {}
    for r in rows_raw:
        d = r["district_name"] or "未标注"
        a = r["business_area"] or "未标注板块"
        if a == "未标注板块":
            continue
        c = _STREET_CENTROIDS.get(f"{d}|{a}")
        if not c:
            continue
        n = int(r["count"] or 0)
        valid_n = int(r["valid_price_count"] or 0)
        price_sum = float(r["price_sum"] or 0)
        avg = round(price_sum / valid_n, 1) if valid_n else None
        item = {
            "street_key": "s:" + f"{d}|{a}", "name": a, "business_area": a, "district_name": d,
            "count": n, "valid_price_count": valid_n,
            "avg_unit_price": avg,
            "min_unit_price": round(float(r["min_unit_price"]), 1) if r["min_unit_price"] is not None else None,
            "max_unit_price": round(float(r["max_unit_price"]), 1) if r["max_unit_price"] is not None else None,
            "n_xinfang": int(r["n_xinfang"] or 0),
            "n_ershoufang": int(r["n_ershoufang"] or 0), "source_count": int(r["source_count"] or 0),
            "community_count": int(r["community_count"] or 0), "lon": c["lon"], "lat": c["lat"], "geo_level": "street",
        }
        streets.append(item)
        dg = dgroups.setdefault(d, {"district_name": d, "count": 0, "valid_price_count": 0,
                                    "price_sum": 0.0, "lon_sum": 0.0, "lat_sum": 0.0,
                                    "min_unit_price": None, "max_unit_price": None})
        dg["count"] += n
        dg["valid_price_count"] += valid_n
        dg["price_sum"] += price_sum
        dg["lon_sum"] += c["lon"] * n
        dg["lat_sum"] += c["lat"] * n
        if item["min_unit_price"] is not None:
            dg["min_unit_price"] = item["min_unit_price"] if dg["min_unit_price"] is None else min(dg["min_unit_price"], item["min_unit_price"])
        if item["max_unit_price"] is not None:
            dg["max_unit_price"] = item["max_unit_price"] if dg["max_unit_price"] is None else max(dg["max_unit_price"], item["max_unit_price"])
    streets.sort(key=lambda x: (-x["count"], x["street_key"]))
    districts = []
    for d, g in dgroups.items():
        if not g["count"]:
            continue
        districts.append({
            "district_name": d, "count": g["count"], "valid_price_count": g["valid_price_count"],
            "avg_unit_price": round(g["price_sum"] / g["valid_price_count"], 1) if g["valid_price_count"] else None,
            "min_unit_price": g["min_unit_price"], "max_unit_price": g["max_unit_price"],
            "lon": round(g["lon_sum"] / g["count"], 7), "lat": round(g["lat_sum"] / g["count"], 7),
        })
    districts.sort(key=lambda x: -x["count"])
    _resp = {
        "streets": streets, "districts": districts, "returned": len(streets),
        "total_streets": len(streets), "total_listings": int(total_all), "priced_listings": sum(x["count"] for x in streets),
        "valid_priced_listings": sum(x["valid_price_count"] for x in streets),
        "crs": "EPSG:4326", "price_unit": "元/㎡",
        "note": "街道/板块价格按当前筛选条件实时汇总；均价/区间仅计 1,000–300,000 元/㎡ 且未标记 suspect/low 的样本；count 仍为该板块有单价的房源数；位置沿用全量房源的板块质心。",
    }
    if len(_MAP_STREET_CACHE) > 48:
        _MAP_STREET_CACHE.clear()
    _MAP_STREET_CACHE[_key] = (time.time(), _resp)
    return _resp


@app.get("/api/map/location-listings")
def map_location_listings(
    location_key: str, source: str = "", district: str = "", price_min: float | None = None,
    price_max: float | None = None, rooms: str = "", property_type: str = "", orientation: str = "",
    decoration: str = "", building_type: str = "", floor_level: str = "",
    build_year_min: int | None = None, build_year_max: int | None = None,
    house_age_min: int | None = None, house_age_max: int | None = None,
    total_floors_min: int | None = None, total_floors_max: int | None = None,
    area_min: float | None = None, area_max: float | None = None,
    total_price_min: float | None = None, total_price_max: float | None = None,
    follow_min: int | None = None, status: str = "",
    business_area: str = "", subway_station: str = "", floor_exact: int | None = None,
    page: int = Query(1, ge=1), page_size: int = Query(30, ge=1, le=100),
):
    """All listings at one location (for the 'multiple listings at the same place' list popup)."""
    con = conn()
    where, params = _map_filters(
        source, district, price_min, price_max, rooms, property_type=property_type, orientation=orientation,
        decoration=decoration, building_type=building_type, floor_level=floor_level,
        build_year_min=build_year_min, build_year_max=build_year_max, house_age_min=house_age_min,
        house_age_max=house_age_max, total_floors_min=total_floors_min, total_floors_max=total_floors_max,
        area_min=area_min, area_max=area_max, total_price_min=total_price_min,
        total_price_max=total_price_max, follow_min=follow_min, status=status,
        business_area=business_area, subway_station="", floor_exact=floor_exact,
    )
    subway_join = ""
    if subway_station:
        subway_join = " JOIN listing_subway s ON s.source=p.source AND s.source_id=p.source_id"
        where.append("s.station = ?")
        params.append(subway_station)
    where.append("p.location_key = ?")
    params.append(location_key)
    wsql = " AND ".join(where)
    total = con.execute(
        f"SELECT COUNT(*) FROM listing_points p{subway_join} JOIN listings l ON l.source=p.source AND l.source_id=p.source_id WHERE {wsql}",
        params,
    ).fetchone()[0]
    data = rows(
        con,
        f"""SELECT l.*,
                   p.location_key,p.lon,p.lat,p.coord_precision,p.geo_level,p.building_name,p.match_method,
                   d.address AS fang_address,d.publish_date AS fang_publish_date,
                   d.business_avg_price,d.business_mom_pct,d.raw_path AS fang_detail_raw
            FROM listing_points p{subway_join} JOIN listings l ON l.source=p.source AND l.source_id=p.source_id
            LEFT JOIN fang_details d ON d.source_id=l.source_id AND l.source='fang'
            WHERE {wsql}
            ORDER BY l.unit_price_yuan_sqm IS NULL, l.unit_price_yuan_sqm DESC, l.source, l.source_id
            LIMIT ? OFFSET ?""",
        [*params, page_size, (page - 1) * page_size],
    )
    for r in data:
        r["tags"] = parse_json_field(r.pop("tags_json", None), [])
        r["extra"] = parse_json_field(r.pop("extra_json", None), {})
        r["property_type"] = r.get("property_type") or "ershoufang"
    loc = one(
        con,
        """SELECT location_key, lon, lat, district_name,
                  CASE WHEN geo_level IN ('business_area','district') THEN NULL ELSE community_name END AS community_name,
                  building_name,
                  geo_level, coord_precision, match_method, community_key
           FROM listing_points WHERE location_key=? LIMIT 1""",
        (location_key,),
    )
    con.close()
    return {
        "items": data, "location": loc, "total": total, "page": page, "page_size": page_size,
        "pages": math.ceil(total / page_size) if total else 0,
    }


@app.get("/api/map/location-of")
def map_location_of(source: str, source_id: str):
    """Resolve one listing to its map location (used by map.html?focus=source:id)."""
    con = conn()
    r = one(
        con,
        """SELECT location_key, lon, lat, district_name, community_name, building_name, geo_level, coord_precision, match_method
           FROM listing_points WHERE source=? AND source_id=?""",
        (source, source_id),
    )
    con.close()
    if not r:
        raise HTTPException(404, "location not found")
    return r


@app.get("/api/search")
def search(q: str = Query("", max_length=60), limit: int = Query(6, ge=1, le=20)):
    """Keyword search for the map sidebar: communities, streets, business areas, districts and listings."""
    text = (q or "").strip()
    if not text:
        return {"q": "", "groups": [], "total": 0}
    cache_key = f"{text.lower()}|{limit}"
    hit = _SEARCH_CACHE.get(cache_key)
    if hit is not None and (time.time() - hit[0]) < 300:
        return hit[1]
    low = text.lower()
    like = "%" + _like_escape(text) + "%"
    prefix = _like_escape(text) + "%"

    def rank(name: Any) -> int:
        n = str(name or "").lower()
        return 0 if n == low else (1 if n.startswith(low) else 2)

    static = _search_static()
    groups: list[dict] = []
    con = conn()
    try:
        # Communities (小区)
        c_rows = rows(
            con,
            """SELECT community_key,display_name,district_name,listing_count,avg_unit_price,lon,lat
               FROM community_summary WHERE display_name LIKE ? ESCAPE '\\' AND lon IS NOT NULL
               ORDER BY listing_count DESC LIMIT 40""",
            (like,),
        )
        c_rows.sort(key=lambda r: (rank(r["display_name"]), -(r["listing_count"] or 0)))
        c_items = []
        for r in c_rows[:limit]:
            loc = one(
                con,
                """SELECT location_key, AVG(lon) lon, AVG(lat) lat FROM listing_points
                   WHERE community_key=? AND location_key IS NOT NULL
                   GROUP BY location_key ORDER BY COUNT(*) DESC LIMIT 1""",
                (r["community_key"],),
            )
            lon = loc["lon"] if loc and loc.get("lon") is not None else r["lon"]
            lat = loc["lat"] if loc and loc.get("lat") is not None else r["lat"]
            sub = f"{r['district_name'] or '郑州'} · {int(r['listing_count'] or 0):,} 套"
            if r.get("avg_unit_price"):
                sub += f" · {int(round(r['avg_unit_price'])):,} 元/㎡"
            c_items.append({
                "type": "community", "id": r["community_key"], "name": r["display_name"],
                "district": r["district_name"] or "", "sub": sub, "count": int(r["listing_count"] or 0),
                "avg_unit_price": r["avg_unit_price"], "lon": lon, "lat": lat,
                "location_key": loc["location_key"] if loc else None, "community_key": r["community_key"],
            })
        if c_items:
            groups.append({"type": "community", "label": "小区", "items": c_items})

        # Streets / blocks (街道 / 板块)
        s_items = []
        for s in sorted([x for x in static["streets"] if low in x["name"].lower()], key=lambda x: (rank(x["name"]), -x["count"]))[:limit]:
            s_items.append({
                "type": "street", "id": s["street_key"], "name": s["name"], "district": s["district"],
                "sub": f"{s['district']} · {s['count']:,} 条房源 · {int(round(s['avg_unit_price'] or 0)):,} 元/㎡",
                "count": s["count"], "avg_unit_price": s["avg_unit_price"], "lon": s["lon"], "lat": s["lat"],
                "street_key": s["street_key"],
            })
        if s_items:
            groups.append({"type": "street", "label": "街道 / 板块", "items": s_items})

        # Business areas (商圈)
        b_items = []
        for b in sorted([x for x in static["businesses"] if low in x["name"].lower()], key=lambda x: (rank(x["name"]), -x["count"]))[:max(2, min(limit, 5))]:
            b_items.append({
                "type": "business", "id": b["name"], "name": b["name"], "district": b["district"],
                "sub": f"商圈 · {b['count']:,} 条房源 · {int(round(b['avg_unit_price'] or 0)):,} 元/㎡",
                "count": b["count"], "avg_unit_price": b["avg_unit_price"], "lon": b["lon"], "lat": b["lat"],
            })
        if b_items:
            groups.append({"type": "business", "label": "商圈", "items": b_items})

        # Districts (区县)
        d_items = []
        for d in sorted([x for x in static["districts"] if low in x["name"].lower()], key=lambda x: (rank(x["name"]), -x["count"]))[:2]:
            d_items.append({
                "type": "district", "id": d["name"], "name": d["name"], "district": d["name"],
                "sub": f"区县 · {d['count']:,} 条房源", "count": d["count"],
                "avg_unit_price": d["avg_unit_price"], "lon": d["lon"], "lat": d["lat"],
            })
        if d_items:
            groups.append({"type": "district", "label": "区县", "items": d_items})

        # Listings (关键词): FTS5 trigram for 3+ chars, LIKE fallback for 1-2 chars
        l_items: list[dict] = []

        def listing_item(lr: dict) -> dict:
            parts = [p for p in (lr.get("community_name"), lr.get("district_name")) if p]
            price = ""
            if lr.get("total_price_wan") is not None:
                price = f"{float(lr['total_price_wan']):g} 万"
            elif lr.get("unit_price_yuan_sqm") is not None:
                price = f"{int(round(float(lr['unit_price_yuan_sqm']))):,} 元/㎡"
            sub = " · ".join(parts)
            if price:
                sub = (sub + " · " + price) if sub else price
            return {
                "type": "listing", "id": f"{lr['source']}:{lr['source_id']}",
                "name": lr.get("title") or lr.get("community_name") or "房源", "sub": sub,
                "community_name": lr.get("community_name") or "", "district": lr.get("district_name") or "",
                "property_type": lr.get("property_type") or "ershoufang",
                "total_price_wan": lr.get("total_price_wan"), "unit_price_yuan_sqm": lr.get("unit_price_yuan_sqm"),
                "lon": lr.get("lon"), "lat": lr.get("lat"), "location_key": lr.get("location_key"),
                "source": lr.get("source"), "source_id": lr.get("source_id"),
            }

        if len(text) >= 3:
            fts = '"' + text.replace('"', '""') + '"'
            try:
                frows = rows(
                    con,
                    """SELECT source,source_id FROM listings_fts WHERE listings_fts MATCH ? ORDER BY rank LIMIT 40""",
                    (fts,),
                )
            except sqlite3.OperationalError:
                frows = []
            seen: set[str] = set()
            for fr in frows:
                lr = one(
                    con,
                    """SELECT l.source,l.source_id,l.title,l.community_name,l.district_name,l.business_area,
                              l.total_price_wan,l.unit_price_yuan_sqm,l.property_type,p.location_key,p.lon,p.lat
                       FROM listings l JOIN listing_points p ON p.source=l.source AND p.source_id=l.source_id
                       WHERE l.source=? AND l.source_id=? AND p.location_key IS NOT NULL AND p.lon IS NOT NULL""",
                    (fr["source"], fr["source_id"]),
                )
                if not lr or lr["location_key"] in seen:
                    continue
                seen.add(lr["location_key"])
                l_items.append(listing_item(lr))
                if len(l_items) >= limit:
                    break
        else:
            lrows = rows(
                con,
                """SELECT l.source,l.source_id,l.title,l.community_name,l.district_name,l.business_area,
                          l.total_price_wan,l.unit_price_yuan_sqm,l.property_type,p.location_key,p.lon,p.lat
                   FROM listings l JOIN listing_points p ON p.source=l.source AND p.source_id=l.source_id
                   WHERE (l.title LIKE ? ESCAPE '\\' OR l.community_name LIKE ? ESCAPE '\\')
                     AND p.location_key IS NOT NULL AND p.lon IS NOT NULL
                   ORDER BY CASE WHEN l.community_name = ? THEN 0 WHEN l.community_name LIKE ? ESCAPE '\\' THEN 1 ELSE 2 END,
                            l.unit_price_yuan_sqm DESC
                   LIMIT 40""",
                (like, like, text, prefix),
            )
            seen = set()
            for lr in lrows:
                if lr["location_key"] in seen:
                    continue
                seen.add(lr["location_key"])
                l_items.append(listing_item(lr))
                if len(l_items) >= limit:
                    break
        if l_items:
            groups.append({"type": "listing", "label": "房源关键词", "items": l_items})
    finally:
        con.close()

    result = {"q": text, "groups": groups, "total": sum(len(g["items"]) for g in groups)}
    if len(_SEARCH_CACHE) > 128:
        _SEARCH_CACHE.clear()
    _SEARCH_CACHE[cache_key] = (time.time(), result)
    return result


@app.get("/api/trends")
def trends(scope: str = ""):
    con = conn()
    if scope:
        data = rows(con, "SELECT * FROM price_trends WHERE scope=? ORDER BY period,metric", (scope,))
    else:
        data = rows(con, "SELECT * FROM price_trends ORDER BY scope,period,metric")
    scopes = [r[0] for r in con.execute("SELECT DISTINCT scope FROM price_trends ORDER BY scope")]
    con.close()
    return {"items": data, "scopes": scopes}


@app.get("/api/map/communities")
def map_communities(
    district: str = "", source: str = "", business_area: str = "", subway_station: str = "",
    limit: int = Query(12000, ge=1, le=30000),
):
    con = conn()
    where = ["lon IS NOT NULL"]
    params: list[Any] = []
    if district:
        where.append("district_name = ?")
        params.append(district)
    if source:
        where.append("source_counts LIKE ?")
        params.append(f'%"{source}"%')
    if business_area:
        where.append(
            "community_key IN (SELECT lp.community_key FROM listing_points lp "
            "JOIN listings l ON l.source=lp.source AND l.source_id=lp.source_id "
            "WHERE lp.community_key IS NOT NULL AND l.business_area=?)"
        )
        params.append(business_area)
    if subway_station:
        where.append(
            "community_key IN (SELECT lp.community_key FROM listing_subway s "
            "JOIN listing_points lp ON lp.source=s.source AND lp.source_id=s.source_id "
            "WHERE s.station=? AND lp.community_key IS NOT NULL)"
        )
        params.append(subway_station)
    data = rows(
        con,
        f"""SELECT community_key,display_name,district_name,listing_count,source_counts,
                   avg_unit_price,median_unit_price,avg_area,top_layouts,lon,lat,coord_precision
            FROM community_summary WHERE {' AND '.join(where)} ORDER BY listing_count DESC LIMIT ?""",
        [*params, limit],
    )
    for r in data:
        r["source_counts"] = parse_json_field(r.pop("source_counts", None), {})
        r["top_layouts"] = parse_json_field(r.pop("top_layouts", None), [])
    con.close()
    return {"items": data, "returned": len(data), "crs": "EPSG:4326"}


@app.get("/api/screenshots")
def screenshots():
    p = WEB / "screenshots.json"
    return {"items": json.loads(p.read_text(encoding="utf-8")) if p.exists() else []}


@app.get("/api/stats/price_distribution")
def price_distribution(district: str = "", source: str = ""):
    con = conn()
    where = [price_valid_sql()]
    params: list[Any] = []
    if district:
        where.append("district_name = ?")
        params.append(district)
    if source:
        where.append("source = ?")
        params.append(source)
    data = rows(
        con,
        f"""SELECT CAST(unit_price_yuan_sqm / 2000 AS INTEGER) * 2000 AS bucket, COUNT(*) AS n
            FROM listings WHERE {' AND '.join(where)} GROUP BY bucket ORDER BY bucket""",
        params,
    )
    total = sum(x["n"] for x in data)
    con.close()
    return {"items": data, "total": total, "bucket_width": 2000, "unit": "元/㎡"}


@app.get("/api/geoserver")
def geoserver_info():
    base = "http://127.0.0.1:8600/geoserver"
    result = {"url": base, "online": False, "layers": [
        {"name": "zz:zz_districts", "title": "郑州区县汇总（均价分级）", "type": "polygon"},
        {"name": "zz:zz_overture_admin", "title": "Overture Maps Divisions（郑州 14 个单元）", "type": "polygon"},
        {"name": "zz:zz_listings", "title": "可定位房源点（WGS84）", "type": "point"},
        {"name": "zz:zz_communities", "title": "小区质心（按价格）", "type": "point"},
        {"name": "zz:zz_pois", "title": "OSM 公共服务设施", "type": "point"},
    ]}
    try:
        r = requests.get(f"{base}/wfs?service=WFS&version=1.1.0&request=GetCapabilities", timeout=2.5)
        result["online"] = r.status_code == 200 and "WFS_Capabilities" in r.text
        result["http_status"] = r.status_code
    except Exception as exc:
        result["error"] = str(exc)[:160]
    result["wfs_urls"] = {
        l["name"]: f"{base}/zz/ows?service=WFS&version=1.1.0&request=GetFeature&typeName={l['name']}&outputFormat=application/json"
        for l in result["layers"]
    }
    return result


@app.get("/api/geo/{name}")
def geo_file(name: str):
    if not re.fullmatch(r"[A-Za-z0-9_\-]+\.geojson", name):
        raise HTTPException(400, "invalid layer name")
    p = DATA / "geo" / name
    if not p.exists():
        raise HTTPException(404, "layer not found")
    return FileResponse(p, media_type="application/geo+json")


@app.get("/", include_in_schema=False)
def home_redirect():
    """The map is now the landing page; the former overview was removed."""
    return RedirectResponse("/map.html", status_code=302)


@app.get("/index.html", include_in_schema=False)
def legacy_home_redirect():
    return RedirectResponse("/map.html", status_code=301)


@app.get("/gallery.html", include_in_schema=False)
def legacy_gallery_redirect():
    """Screenshot archive page removed; screenshots now live inside listing cards."""
    return RedirectResponse("/map.html", status_code=302)


@app.get("/gis.html", include_in_schema=False)
def legacy_gis_redirect():
    """Web GIS page removed; the front end only ships the map and trends pages."""
    return RedirectResponse("/map.html", status_code=302)


if RAW.joinpath("screenshots").exists():
    app.mount("/screenshots", StaticFiles(directory=str(RAW / "screenshots")), name="screenshots")
if DATA.exists():
    app.mount("/data", StaticFiles(directory=str(DATA)), name="data")
if (ROOT / "docs").exists():
    app.mount("/docs", StaticFiles(directory=str(ROOT / "docs")), name="docs")
if WEB.exists():
    app.mount("/", StaticFiles(directory=str(WEB), html=True), name="web")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8788)
    args = parser.parse_args()
    import uvicorn
    uvicorn.run("serve:app", host=args.host, port=args.port, reload=False, log_level="info")
