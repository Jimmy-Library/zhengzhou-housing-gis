"""Fallback composer from already-downloaded raw OSM and geoBoundaries probes.

Writes only to work/fallback_geo.  The geodata worker's richer outputs in
data/geo are preferred when present.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

from shapely.geometry import shape, mapping
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "work" / "geodata" / "raw"
OUT = ROOT / "work" / "fallback_geo"

NAME_MAP = {
    "Jinshui District": "金水区", "Erqi District": "二七区", "Zhongyuan District": "中原区",
    "Guancheng District": "管城回族区", "Huiji District": "惠济区", "Shangjie District": "上街区",
    "Zhengzhou": "郑州市", "Zhongmu County": "中牟县", "Xinzheng City": "新郑市",
    "Xingyang City": "荥阳市", "Xinmi City": "新密市",
    "Dengfeng City": "登封市", "Gongyi City": "巩义市",
}


def write_fc(path: Path, features: list[dict], name: str) -> None:
    path.write_text(json.dumps({"type": "FeatureCollection", "name": name, "features": features}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    OUT.mkdir(parents=True, exist_ok=True)
    # OSM Nominatim probe
    probe = json.loads((RAW / "osm" / "nominatim_lookup_probe.json").read_text(encoding="utf-8"))
    osm_features = []
    for it in probe:
        g = it.get("geojson")
        if not g:
            continue
        name_full = it.get("display_name", "")
        name = name_full.split(",")[0].strip()
        district = "郑州市" if name == "郑州市" else ("航空港区" if "航空港" in name else NAME_MAP.get(name, name))
        osm_features.append({
            "type": "Feature", "geometry": g,
            "properties": {"name": name, "district_name": district, "admin_level": 7 if district == "航空港区" else (5 if district == "郑州市" else 6),
                           "osm_type": it.get("osm_type"), "osm_id": it.get("osm_id"),
                           "source": "OpenStreetMap / Nominatim", "license": "ODbL-1.0"},
        })
    write_fc(OUT / "zz_osm_admin.geojson", osm_features, "zz_osm_admin")

    # geoBoundaries ADM3
    gb = json.loads((RAW / "geoboundaries" / "geoBoundaries-CHN-ADM3.geojson").read_text(encoding="utf-8"))
    gb_features = []
    for f in gb["features"]:
        p = f.get("properties", {})
        if p.get("shapeName") in NAME_MAP and NAME_MAP[p["shapeName"]] != "郑州市":
            gb_features.append({
                "type": "Feature", "geometry": f["geometry"],
                "properties": {"district_name": NAME_MAP[p["shapeName"]], "name_en": p["shapeName"],
                               "shape_id": p.get("shapeID"), "source": "geoBoundaries gbOpen ADM3",
                               "license": "CC-BY-4.0", "boundary_type": "formal_administrative"},
            })
    write_fc(OUT / "zz_geoboundaries_admin.geojson", gb_features, "zz_geoboundaries_admin")

    # Canonical polygon layer from formal districts + aviation functional zone.
    canonical = []
    seen = set()
    for f in gb_features:
        name = f["properties"]["district_name"]
        if name in ("金水区", "二七区", "中原区", "管城回族区", "惠济区", "上街区") and name not in seen:
            canonical.append({"type": "Feature", "geometry": f["geometry"],
                              "properties": {"district_name": name, "geometry_source": "geoBoundaries ADM3 (formal district)"}})
            seen.add(name)
    for f in osm_features:
        if f["properties"]["district_name"] == "航空港区":
            canonical.append({"type": "Feature", "geometry": f["geometry"],
                              "properties": {"district_name": "航空港区", "geometry_source": "OpenStreetMap boundary relation (functional zone)"}})
            seen.add("航空港区")
    write_fc(OUT / "zz_districts.geojson", canonical, "zz_districts_fallback")

    # OSM POIs
    data = json.loads((RAW / "osm" / "overpass_poi_probe.json").read_text(encoding="utf-8"))
    poi = []
    for e in data.get("elements", []):
        t = e.get("tags") or {}
        name = t.get("name") or t.get("name:zh")
        if not name:
            continue
        cat = None
        if t.get("station") == "subway" or t.get("railway") == "station" or t.get("public_transport") == "station":
            cat = "subway_station"
        elif t.get("amenity") in ("school", "college", "university", "kindergarten"):
            cat = "education"
        elif t.get("amenity") in ("hospital", "clinic", "doctors") or t.get("healthcare") in ("hospital", "clinic"):
            cat = "hospital"
        elif t.get("leisure") in ("park", "garden", "nature_reserve"):
            cat = "park"
        elif t.get("shop") in ("mall", "department_store"):
            cat = "shopping_mall"
        if not cat:
            continue
        lon = lat = None
        if "lon" in e and "lat" in e:
            lon, lat = e["lon"], e["lat"]
        elif e.get("center"):
            lon, lat = e["center"].get("lon"), e["center"].get("lat")
        elif e.get("geometry"):
            try:
                geom = shape({"type": "LineString", "coordinates": [[g["lon"], g["lat"]] for g in e["geometry"]]})
                if e["type"] == "way" and len(e["geometry"]) >= 4:
                    geom = shape({"type": "Polygon", "coordinates": [[[g["lon"], g["lat"]] for g in e["geometry"]]]})
                c = geom.centroid if geom.is_valid else geom.centroid
                lon, lat = c.x, c.y
            except Exception:
                pass
        if lon is None or lat is None or not (112.4 < lon < 114.4 and 34.0 < lat < 35.3):
            continue
        poi.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]},
                    "properties": {"osm_id": f"{e['type'][0]}{e['id']}", "name": name, "poi_class": cat,
                                   "category": cat, "source": "OpenStreetMap / Overpass", "license": "ODbL-1.0"}})
    # de-duplicate identical names close together
    dedup = {}
    for f in poi:
        key = (f["properties"]["name"], round(f["geometry"]["coordinates"][0], 4), round(f["geometry"]["coordinates"][1], 4))
        dedup[key] = f
    write_fc(OUT / "zz_osm_poi.geojson", list(dedup.values()), "zz_osm_poi_fallback")
    print("fallback features:", {n: len(json.loads((OUT / f).read_text(encoding="utf-8"))["features"]) for n, f in [
        ("osm_admin", "zz_osm_admin.geojson"), ("geoboundaries", "zz_geoboundaries_admin.geojson"),
        ("districts", "zz_districts.geojson"), ("poi", "zz_osm_poi.geojson")]})


if __name__ == "__main__":
    main()
