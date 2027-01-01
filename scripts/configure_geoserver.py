"""Build shapefiles from the snapshot and publish them to local GeoServer (WFS/WMS)."""
from __future__ import annotations

import argparse
import io
import json
import shutil
import sqlite3
import sys
import zipfile
from pathlib import Path
from typing import Any

import requests
import shapefile
from shapely.geometry import shape
from shapely.geometry.polygon import orient

from common import DATA, ROOT, WORK, URBAN_DISTRICTS

GS = "http://127.0.0.1:8600/geoserver"
AUTH = ("admin", "geoserver")
WGS84_WKT = 'GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563]],PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]]'


def make_writer(name: str, out_dir: Path) -> shapefile.Writer:
    out_dir.mkdir(parents=True, exist_ok=True)
    w = shapefile.Writer(str(out_dir / name), shapeType=shapefile.POINT, encoding="utf-8")
    w.field("name", "C", 120)
    w.field("district", "C", 40)
    w.field("listings", "N", 10, 0)
    w.field("price", "N", 12, 1)
    w.field("lon", "N", 14, 7)
    w.field("lat", "N", 14, 7)
    return w


def finalize(w: shapefile.Writer, name: str, out_dir: Path, shape_type: int) -> None:
    w.field("category", "C", 30)
    w.field("extra", "C", 80)
    w.close()
    base = out_dir / name
    (base.with_suffix(".prj")).write_text(WGS84_WKT, encoding="ascii")
    (base.with_suffix(".cpg")).write_text("UTF-8", encoding="ascii")


def write_points(name: str, out_dir: Path, rows: list[dict]) -> Path:
    out = out_dir / name
    w = shapefile.Writer(str(out), shapeType=shapefile.POINT, encoding="utf-8")
    w.field("pid", "C", 32)
    w.field("name", "C", 120)
    w.field("district", "C", 40)
    w.field("src", "C", 12)
    w.field("listings", "N", 10, 0)
    w.field("price", "N", 12, 1)
    w.field("layout", "C", 24)
    w.field("area", "N", 10, 2)
    w.field("lon", "N", 14, 7)
    w.field("lat", "N", 14, 7)
    w.field("prec", "C", 60)
    w.field("url", "C", 250)
    for r in rows:
        w.point(float(r["lon"]), float(r["lat"]))
        w.record(
            str(r.get("pid", ""))[:32], str(r.get("name", ""))[:120], str(r.get("district", ""))[:40],
            str(r.get("src", ""))[:12], int(r.get("listings") or 0), float(r.get("price") or 0),
            str(r.get("layout", ""))[:24], float(r.get("area") or 0), float(r["lon"]), float(r["lat"]),
            str(r.get("prec", ""))[:60], str(r.get("url", ""))[:250],
        )
    w.close()
    (out.with_suffix(".prj")).write_text(WGS84_WKT, encoding="ascii")
    (out.with_suffix(".cpg")).write_text("UTF-8", encoding="ascii")
    return out


def zip_shapefile(base: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for ext in [".shp", ".shx", ".dbf", ".prj", ".cpg"]:
            p = base.with_suffix(ext)
            if p.exists():
                z.write(p, p.name)
    return buf.getvalue()


def build_layers(directory: Path) -> dict[str, Path]:
    if directory.exists():
        shutil.rmtree(directory)
    directory.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DATA / "zz_property.sqlite3")
    con.row_factory = sqlite3.Row
    # 1. District polygons
    geo_path = DATA / "geo" / "zz_districts.geojson"
    if not geo_path.exists():
        raise SystemExit("Missing data/geo/zz_districts.geojson")
    geo = json.loads(geo_path.read_text(encoding="utf-8"))
    summary = {r["district_name"]: dict(r) for r in con.execute("SELECT * FROM district_summary")}
    name = "zz_districts"
    w = shapefile.Writer(str(directory / name), shapeType=shapefile.POLYGON, encoding="utf-8")
    w.field("dname", "C", 40)
    w.field("dshort", "C", 30)
    w.field("listings", "N", 10, 0)
    w.field("comms", "N", 10, 0)
    w.field("refprice", "N", 12, 1)
    w.field("refmom", "N", 8, 2)
    w.field("avgunit", "N", 12, 1)
    w.field("period", "C", 10)
    for f in geo.get("features", []):
        p = f.get("properties") or {}
        n = p.get("district_name") or p.get("name") or p.get("name_zh") or p.get("display_name") or ""
        # canonicalise through summary contains-match when possible
        canon = None
        for k in summary:
            if not k:
                continue
            if k == n or (n and (k.startswith(n) or n.startswith(k.replace("回族", "")))):
                canon = k; break
        canon = canon or n
        s = summary.get(canon, {})
        geom = shape(f["geometry"])
        polys = list(geom.geoms) if geom.geom_type == "MultiPolygon" else [geom]
        rings = []
        for poly in polys:
            poly = orient(poly, sign=-1.0)  # exterior clockwise for shapefile
            rings.append([list(c) for c in poly.exterior.coords])
            for hole in poly.interiors:
                rings.append([list(c) for c in hole.coords])
        w.poly(rings)
        w.record(canon[:40], str(s.get("short_name") or "")[:30], int(s.get("listing_count") or 0),
                 int(s.get("community_count") or 0), float(s.get("latest_reference_price") or 0),
                 float(s.get("reference_mom_pct") or 0), float(s.get("avg_unit_price") or 0),
                 str(s.get("reference_period") or ""))
    w.close()
    for ext, txt in [(".prj", WGS84_WKT), (".cpg", "UTF-8")]:
        (directory / (name + ext)).write_text(txt, encoding="ascii")
    # 1b. Overture Maps Divisions (14 verified polygons; identical to OSM geometry but
    # carries release/GERS/subtype metadata). Published as its own WFS/WMS layer.
    ov_path = DATA / "geo" / "zz_overture_admin.geojson"
    if ov_path.exists():
        ov = json.loads(ov_path.read_text(encoding="utf-8"))
        name = "zz_overture_admin"
        w = shapefile.Writer(str(directory / name), shapeType=shapefile.POLYGON, encoding="utf-8")
        w.field("dname", "C", 60)
        w.field("grp", "C", 24)
        w.field("level_zh", "C", 70)
        w.field("subtype", "C", 24)
        w.field("admlevel", "N", 4, 0)
        w.field("gers", "C", 40)
        w.field("area_km2", "N", 14, 2)
        w.field("population", "N", 14, 0)
        w.field("parent", "C", 50)
        for f in ov.get("features", []):
            p = f.get("properties") or {}
            geom = shape(f["geometry"])
            polys = list(geom.geoms) if geom.geom_type == "MultiPolygon" else [geom]
            rings = []
            for poly in polys:
                poly = orient(poly, sign=-1.0)
                rings.append([list(c) for c in poly.exterior.coords])
                for hole in poly.interiors:
                    rings.append([list(c) for c in hole.coords])
            w.poly(rings)
            w.record(str(p.get("name") or "")[:60], str(p.get("group") or "")[:24],
                     str(p.get("level_zh") or "")[:70], str(p.get("overture_subtype") or "")[:24],
                     int(p.get("overture_admin_level") or 0), str(p.get("overture_division_id") or "")[:40],
                     float(p.get("area_km2") or 0), int(p.get("population") or 0),
                     str(p.get("parent_name") or "")[:50])
        w.close()
        for ext, txt in [(".prj", WGS84_WKT), (".cpg", "UTF-8")]:
            (directory / (name + ext)).write_text(txt, encoding="ascii")
    # 2. Geocoded listings
    rows = []
    for r in con.execute(
        """SELECT p.source,p.source_id,p.community_name,p.district_name,p.lon,p.lat,p.coord_precision,
                  l.unit_price_yuan_sqm,l.total_price_wan,l.layout,l.area_sqm,l.url
           FROM listing_points p JOIN listings l ON l.source=p.source AND l.source_id=p.source_id
           WHERE p.lon IS NOT NULL"""
    ):
        rows.append({
            "pid": f"{r['source']}:{r['source_id']}", "name": r["community_name"] or "",
            "district": r["district_name"] or "", "src": r["source"], "listings": 1,
            "price": r["unit_price_yuan_sqm"] or 0, "layout": r["layout"] or "",
            "area": r["area_sqm"] or 0, "lon": r["lon"], "lat": r["lat"],
            "prec": r["coord_precision"] or "", "url": r["url"] or "",
        })
    write_points("zz_listings", directory, rows)
    # 3. Community centroids
    rows = []
    for i, r in enumerate(con.execute("SELECT * FROM community_summary WHERE lon IS NOT NULL ORDER BY listing_count DESC"), 1):
        rows.append({
            "pid": f"C{i:05d}", "name": r["display_name"], "district": r["district_name"] or "",
            "src": "multi", "listings": r["listing_count"], "price": r["avg_unit_price"] or 0,
            "layout": "", "area": r["avg_area"] or 0, "lon": r["lon"], "lat": r["lat"],
            "prec": r["coord_precision"] or "", "url": "",
        })
    write_points("zz_communities", directory, rows)
    # 4. OSM POIs
    poi_path = DATA / "geo" / "zz_osm_poi.geojson"
    rows = []
    if poi_path.exists():
        pois = json.loads(poi_path.read_text(encoding="utf-8"))
        for f in pois.get("features", []):
            g = f.get("geometry") or {}
            if not g.get("coordinates"):
                continue
            lon, lat = g["coordinates"][:2]
            p = f.get("properties") or {}
            rows.append({
                "pid": str(p.get("osm_id") or p.get("id") or "")[:32], "name": p.get("name") or "",
                "district": p.get("district_name") or p.get("district") or "", "src": "osm",
                "listings": 0, "price": 0, "layout": p.get("poi_class") or p.get("category") or p.get("type") or "",
                "area": 0, "lon": lon, "lat": lat, "prec": "osm", "url": "",
            })
    else:
        # keep a valid empty schema so publishing still succeeds
        pass
    write_points("zz_pois", directory, rows)
    con.close()
    names = ["zz_districts", "zz_overture_admin", "zz_listings", "zz_communities", "zz_pois"]
    return {n: directory / n for n in names if (directory / (n + ".shp")).exists()}


def publish(layers: dict[str, Path]) -> dict[str, Any]:
    s = requests.Session(); s.auth = AUTH
    # Workspace
    r = s.post(GS + "/rest/workspaces", json={"workspace": {"name": "zz"}}, timeout=20)
    print("workspace", r.status_code)
    result: dict[str, Any] = {"workspace": "zz", "layers": {}}
    for name, base in layers.items():
        data = zip_shapefile(base)
        url = f"{GS}/rest/workspaces/zz/datastores/{name}/file.shp"
        r = s.put(url, params={"configure": "all", "update": "overwrite"},
                  data=data, headers={"Content-Type": "application/zip"}, timeout=90)
        print("publish", name, "zip_bytes", len(data), "status", r.status_code, r.text[:180].replace("\n", " "))
        chk = s.get(f"{GS}/rest/layers/zz:{name}.json", timeout=15)
        result["layers"][name] = {"workspace": "zz", "qualified": f"zz:{name}", "upload_status": r.status_code,
                                  "layer_status": chk.status_code, "zip_bytes": len(data)}
    result["finished_at"] = __import__("common").now_iso()
    (WORK / "logs" / "geoserver_publish.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def main() -> None:
    global GS
    parser = argparse.ArgumentParser()
    parser.add_argument("--upload", action="store_true")
    parser.add_argument("--base-url", default=GS)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    layers = build_layers(DATA / "geoserver" / "shapefiles")
    for n, p in layers.items():
        print(n, p.with_suffix(".shp").stat().st_size, "bytes")
    if args.upload:
        GS = args.base_url.rstrip("/")
        print(json.dumps(publish(layers), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
